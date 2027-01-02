"""Bounded source-only dependency graph.

Python AST and Tree-sitter JavaScript/TypeScript grammars parse text, never
import repository modules or execute their build tools. Resolution is deliberately
conservative. "resolved" means a uniquely matched static declaration, not a
guaranteed runtime call. A candidate is explicitly an inference.
"""
from __future__ import annotations

import ast
import hashlib
import posixpath
import re
from collections import defaultdict
from dataclasses import dataclass, field, asdict
from pathlib import PurePosixPath

from tree_sitter import Language, Parser
import tree_sitter_javascript as js
import tree_sitter_typescript as ts

PY_EXT = {'.py'}
JS_EXT = {'.js', '.jsx', '.mjs', '.cjs', '.ts', '.tsx', '.mts', '.cts'}
MAX_SYNTAX_NODES = 350_000
MAX_FILE_NODES = 40_000
MAX_SYMBOLS = 12_000
MAX_EDGES = 36_000
MAX_CANDIDATES = 4
MAX_GRAPH_PATH = 512
MAX_SYMBOL_NAME = 256
HTTP = {'get','post','put','patch','delete','head','options'}


def digest(text: str) -> str:
    return hashlib.sha256(text.encode('utf-8')).hexdigest()


def is_test(path: str) -> bool:
    parts = PurePosixPath(path).parts
    name = parts[-1].lower()
    return (any(p.lower() in {'tests','test','__tests__','spec','specs'} for p in parts)
            or name.startswith('test_') or name.endswith('_test.py')
            or bool(re.search(r'\.(?:test|spec)\.[jt]sx?$', name)))


def suffix(path):
    return PurePosixPath(path).suffix.lower()


def source_lines(text):
    return text.splitlines()


@dataclass
class Node:
    id: str
    path: str
    name: str
    kind: str
    start: int
    end: int
    parent: str | None
    signature: str
    body: str
    test: bool
    default: bool = False
    parameters: tuple[tuple[str,str,bool], ...] | None = None

    def public(self):
        return {'id':self.id,'path':self.path,'name':self.name,'kind':self.kind,'start':self.start,
                'end':self.end,'parent':self.parent,'test':self.test}


@dataclass(frozen=True)
class Edge:
    source: str
    target: str
    path: str
    line: int
    kind: str
    confidence: str
    reason: str

    def public(self):
        return asdict(self)


@dataclass
class Import:
    scope: str
    line: int
    module: str
    member: str | None
    alias: str | None
    relative: int = 0
    language: str = 'python'


@dataclass
class Call:
    scope: str
    line: int
    parts: tuple[str, ...]
    attr: str
    route: tuple[str,str] | None = None
    receiver: tuple[str, ...] = ()
    positional: int | None = None
    keywords: tuple[str, ...] = ()


@dataclass
class Scan:
    path: str
    language: str
    imports: list[Import] = field(default_factory=list)
    calls: list[Call] = field(default_factory=list)
    shadows: dict[str,set[str]] = field(default_factory=lambda:defaultdict(set))
    routes: list[tuple[str,str,str,int]] = field(default_factory=list)
    types: dict[tuple[str,str],tuple[str,...]] = field(default_factory=dict)
    attr_types: dict[tuple[str,str],tuple[str,...]] = field(default_factory=dict)


class Limit(Exception):
    pass


def _dotted(node):
    if isinstance(node, ast.Name):
        return (node.id,)
    if isinstance(node, ast.Attribute):
        base = _dotted(node.value)
        return (*base,node.attr) if base else ()
    return ()


def _py_path(node):
    if isinstance(node, ast.Constant) and isinstance(node.value,str):
        return node.value
    if isinstance(node, ast.JoinedStr):
        return ''.join(x.value if isinstance(x,ast.Constant) and isinstance(x.value,str) else '*' for x in node.values)
    if isinstance(node,ast.BinOp) and isinstance(node.op,ast.Add):
        return (_py_path(node.left) or '*') + (_py_path(node.right) or '*')
    return ''


def _route_path(value):
    # No external URL, query, fragment, credentials or arbitrary markup.
    if not value or len(value)>280 or not value.startswith('/') or value.startswith('//'):
        return None
    value=re.sub(r'\{[^{}]+\}', '*', value)
    if not re.fullmatch(r'/[A-Za-z0-9_./*~%-]*',value) or any(x in {'.','..'} for x in value.split('/')):
        return None
    return value.rstrip('/') or '/'


def _route_matches(left,right):
    a=left.split('/');b=right.split('/')
    return len(a)==len(b) and all(x==y or x=='*' or y=='*' for x,y in zip(a,b))


def _python_module(path):
    p=PurePosixPath(path)
    parts=list(p.with_suffix('').parts)
    if parts and parts[-1]=='__init__':
        parts.pop()
    return '.'.join(parts)


class CodeGraph:
    def __init__(self, files: dict[str,str]):
        self.files=files
        self.nodes: dict[str,Node]={}
        self.modules: dict[str,str]={}
        self.by_name=defaultdict(list)
        self.by_file_name=defaultdict(list)
        self.by_path=defaultdict(list)
        self.by_default_path=defaultdict(list)
        self._node_ordinals={}
        self._test_paths={}
        self.py_modules=defaultdict(list)
        self.edges: list[Edge]=[]
        self._edge_set=set()
        self.scans: list[Scan]=[]
        self.skipped: list[dict]=[]
        self.skipped_count=0
        self.syntax_errors: dict[str, int | None]={}
        self.unsupported_count=0
        self.unresolved_calls=0
        self.unresolved_imports=0
        self.ambiguous_calls=0
        self.ambiguous_imports=0
        self.ambiguous_routes=0
        self.syntax_nodes=0
        self.limited=False
        self.aliases=defaultdict(lambda:defaultdict(list))
        self.routes=defaultdict(list)
        self.routes_by_target=defaultdict(list)
        self.call_shapes: list[tuple[Edge,int,tuple[str,...]]]=[]
        self._parsers={}
        self._parse()
        self._resolve()

    def skip(self,path,reason):
        self.skipped_count+=1
        if len(self.skipped)<30:
            self.skipped.append({'path':path,'reason':reason})

    def add_node(self,path,name,kind,start,end,parent,signature='',body='',default=False,parameters=None):
        if len(self.nodes)>=MAX_SYMBOLS:
            raise Limit('symbol limit')
        if len(name)>MAX_SYMBOL_NAME:
            raise Limit('declaration name length limit')
        base=path+'::'+name
        # Ordinals avoid re-scanning all previous duplicate declarations.
        ordinal=self._node_ordinals.get(base,0)+1
        id=base if ordinal==1 else base+'#'+str(ordinal)
        while id in self.nodes:
            ordinal+=1
            id=base+'#'+str(ordinal)
        self._node_ordinals[base]=ordinal
        if path not in self._test_paths:self._test_paths[path]=is_test(path)
        n=Node(id,path,name,kind,max(1,start),max(1,end),parent,signature,body,self._test_paths[path],default,parameters)
        self.nodes[id]=n
        self.by_path[path].append(id)
        if default:self.by_default_path[path].append(id)
        self.by_file_name[(path,name)].append(id)
        if kind!='module':
            self.by_name[name.rsplit('.',1)[-1]].append(id)
        return id

    def _parse(self):
        for path,body in sorted(self.files.items()):
            ext=suffix(path)
            if ext not in PY_EXT|JS_EXT:
                self.unsupported_count+=1
                continue
            if len(path)>MAX_GRAPH_PATH:
                self.limited=True;self.skip(path,'graph path length limit');continue
            if len(self.nodes)>=MAX_SYMBOLS:
                self.limited=True;self.skip(path,'symbol limit');continue
            module=self.add_node(path,'<module>','module',1,max(1,len(source_lines(body))),None,body=digest(body))
            self.modules[path]=module
            if ext in PY_EXT:
                name=_python_module(path)
                self.py_modules[name].append(module)
                if name.startswith('src.'):
                    self.py_modules[name[4:]].append(module)
        for path,mod in self.modules.items():
            body=self.files[path]
            if self.syntax_nodes>=MAX_SYNTAX_NODES:
                self.limited=True;self.skip(path,'snapshot syntax-node limit');continue
            start_count=len(self.by_path[path])
            try:
                scan=(self._python(path,body,mod) if suffix(path) in PY_EXT else self._javascript(path,body,mod))
                self.scans.append(scan)
            except (SyntaxError, UnicodeError, RecursionError, ValueError, Limit) as exc:
                # _python/_javascript create declarations for this file only.
                # Roll back only that file's additions, not a copy/scan of the
                # entire growing graph on every successful parse.
                for n in reversed(self.by_path[path][start_count:]):
                    removed=self.nodes.pop(n)
                    for index,key in ((self.by_file_name,(path,removed.name)),
                                      (self.by_name,removed.name.rsplit('.',1)[-1])):
                        bucket=index[key]
                        if bucket[-1]==n:bucket.pop()
                        else:bucket.remove(n)
                        if not bucket:index.pop(key,None)
                    if removed.default:
                        bucket=self.by_default_path[path]
                        if bucket[-1]==n:bucket.pop()
                        else:bucket.remove(n)
                        if not bucket:self.by_default_path.pop(path,None)
                    self._node_ordinals.pop(path+'::'+removed.name,None)
                del self.by_path[path][start_count:]
                if isinstance(exc,SyntaxError):
                    # Only explicit parser syntax errors, never timeout/size
                    # limits or raw exception messages from source.
                    self.syntax_errors[path]=exc.lineno if isinstance(exc.lineno,int) and exc.lineno>0 else None
                reason=str(exc) if isinstance(exc,Limit) else 'syntax could not be parsed'
                if isinstance(exc,Limit):self.limited=True
                self.skip(path,reason)

    def _python(self,path,body,mod):
        tree=ast.parse(body)
        lines=source_lines(body)
        nodes=0
        stack=[(tree,mod,None)]
        scan=Scan(path,'python')
        while stack:
            node,scope,class_id=stack.pop()
            nodes+=1
            self.syntax_nodes+=1
            if nodes>MAX_FILE_NODES or self.syntax_nodes>MAX_SYNTAX_NODES:
                raise Limit('syntax-node limit')
            if isinstance(node,(ast.FunctionDef,ast.AsyncFunctionDef,ast.ClassDef)):
                parent=self.nodes[scope]
                name=node.name if parent.kind=='module' else parent.name+'.'+node.name
                isclass=isinstance(node,ast.ClassDef)
                start=min([node.lineno]+[x.lineno for x in node.decorator_list])
                end=node.end_lineno or node.lineno
                if isclass:
                    sig=digest(ast.dump(ast.Tuple(elts=node.bases+node.keywords,ctx=ast.Load()),include_attributes=False))
                    kind='class'
                else:
                    sig=digest(ast.dump(node.args,include_attributes=False)+':'+(ast.dump(node.returns,include_attributes=False) if node.returns else '')+':'+type(node).__name__)
                    kind='method' if parent.kind=='class' else 'function'
                if isclass:
                    # Method bodies have their own symbols. Do not mark the entire
                    # class as changed merely because a method implementation changes.
                    parts=[ast.dump(x,include_attributes=False) for x in node.body if not isinstance(x,(ast.FunctionDef,ast.AsyncFunctionDef,ast.ClassDef))]
                    body_hash=digest(sig+'|'+repr(parts)+'|'+repr([ast.dump(x,include_attributes=False) for x in node.decorator_list]))
                else:body_hash=digest('\n'.join(lines[start-1:end]))
                # Check only plain Python functions, not decorated wrappers or methods.
                params=None
                if kind=='function' and not node.decorator_list:
                    args=node.args
                    combined=[*args.posonlyargs,*args.args]
                    required=len(combined)-len(args.defaults)
                    items=[(a.arg,'POSITIONAL_ONLY' if j<len(args.posonlyargs) else 'POSITIONAL_OR_KEYWORD',j<required) for j,a in enumerate(combined)]
                    if args.vararg:items.append((args.vararg.arg,'VAR_POSITIONAL',True))
                    items.extend((a.arg,'KEYWORD_ONLY',default is None) for a,default in zip(args.kwonlyargs,args.kw_defaults))
                    if args.kwarg:items.append((args.kwarg.arg,'VAR_KEYWORD',True))
                    params=tuple(items)
                new=self.add_node(path,name,kind,start,end,scope,sig,body_hash,parameters=params)
                if isclass:class_id=new
                else:
                    # Parameters are potential lexical shadows, with self/cls handled separately.
                    args=node.args
                    params=[*args.posonlyargs,*args.args,*args.kwonlyargs,*([args.vararg] if args.vararg else []),*([args.kwarg] if args.kwarg else [])]
                    scan.shadows[new].update(a.arg for a in params)
                    for a in params:
                        hint=_dotted(a.annotation)
                        if hint:scan.types[(new,a.arg)]=hint
                    for dec in node.decorator_list:
                        if isinstance(dec,ast.Call) and dec.args:
                            parts=_dotted(dec.func)
                            route=_route_path(_py_path(dec.args[0]))
                            if len(parts)>=2 and parts[-1] in HTTP and ('app' in parts[0].lower() or 'router' in parts[0].lower()) and route:
                                scan.routes.append((parts[-1].upper(),route,new,dec.lineno))
                # Visit the body in the new scope, defaults/decorators in the enclosing scope.
                for child in reversed(node.body):stack.append((child,new,class_id))
                continue
            if isinstance(node,ast.Import):
                for a in node.names:
                    scan.imports.append(Import(scope,node.lineno,a.name,None,a.asname or a.name.split('.')[0]))
            elif isinstance(node,ast.ImportFrom):
                for a in node.names:
                    if a.name=='*':
                        # Unresolved wildcard imports must not look precise.
                        scan.imports.append(Import(scope,node.lineno,node.module or '',None,None,node.level))
                    else:
                        scan.imports.append(Import(scope,node.lineno,node.module or '',a.name,a.asname or a.name,node.level))
            elif isinstance(node,ast.Call):
                parts=_dotted(node.func)
                attr=node.func.attr if isinstance(node.func,ast.Attribute) else (parts[-1] if parts else '')
                route=None
                if attr in HTTP:
                    arg=node.args[0] if node.args else next((k.value for k in node.keywords if k.arg=='url'),None)
                    value=_route_path(_py_path(arg))
                    if value:route=(attr.upper(),value)
                receiver=_dotted(node.func.value.func) if isinstance(node.func,ast.Attribute) and isinstance(node.func.value,ast.Call) else ()
                explicit=not any(isinstance(a,ast.Starred) for a in node.args) and all(k.arg is not None for k in node.keywords) and len({k.arg for k in node.keywords})==len(node.keywords)
                scan.calls.append(Call(scope,node.lineno,parts,attr,route,receiver,len(node.args) if explicit else None,
                                       tuple(k.arg for k in node.keywords if k.arg is not None)))
            elif isinstance(node,(ast.Assign,ast.AnnAssign)):
                targets=node.targets if isinstance(node,ast.Assign) else [node.target]
                hint=_dotted(node.annotation) if isinstance(node,ast.AnnAssign) else ()
                value=node.value
                if not hint and isinstance(value,ast.Name):hint=scan.types.get((scope,value.id),())
                if not hint and isinstance(value,ast.Call):hint=_dotted(value.func)
                if hint:
                    for target in targets:
                        if isinstance(target,ast.Name):scan.types[(scope,target.id)]=hint
                        if class_id and isinstance(target,ast.Attribute) and isinstance(target.value,ast.Name) and target.value.id=='self':
                            scan.attr_types[(class_id,target.attr)]=hint
            elif isinstance(node,ast.Name) and isinstance(node.ctx,(ast.Store,ast.Del)):
                scan.shadows[scope].add(node.id)
            for child in reversed(list(ast.iter_child_nodes(node))):
                stack.append((child,scope,class_id))
        return scan

    def _parser(self,ext):
        key='tsx' if ext=='.tsx' else 'ts' if ext in {'.ts','.mts','.cts'} else 'js'
        if key not in self._parsers:
            language=ts.language_tsx() if key=='tsx' else ts.language_typescript() if key=='ts' else js.language()
            parser=Parser(Language(language))
            # Bounded by source size and syntax-node caps; native parse timeout for
            # pathological inputs on supported Tree-sitter 0.25 bindings.
            parser.timeout_micros=500_000
            self._parsers[key]=parser
        return self._parsers[key]

    def _javascript(self,path,body,mod):
        text=body.encode('utf-8')
        parser=self._parser(suffix(path))
        # Never resume a timed-out parse with a different source buffer.
        parser.reset()
        try:tree=parser.parse(text)
        except ValueError as exc:
            parser.reset()
            raise Limit('parser time limit or invalid parse') from None
        if tree is None:raise Limit('parser time limit')
        if tree.root_node.has_error:
            raise SyntaxError('syntax errors')
        def val(n):
            return text[n.start_byte:n.end_byte].decode('utf-8') if n else ''
        def string(n):
            v=val(n)
            if n and n.type=='string' and len(v)>=2 and v[0] in "'\"" and v[-1]==v[0] and '\\' not in v:
                return v[1:-1]
            return ''
        def fetch_method(options):
            # Literal options only. An unknown object, spread, computed key,
            # shorthand 'method' or duplicate method could override the verb.
            if options is None:return 'GET'
            if options.type!='object':return None
            methods=[]
            for child in options.named_children:
                if child.type=='comment':continue
                if child.type=='shorthand_property_identifier':
                    if val(child)=='method' or chr(92) in val(child):return None
                    continue
                if child.type!='pair':return None
                key=child.child_by_field_name('key')
                if key is None:return None
                if key.type=='property_identifier':name=val(key)
                elif key.type=='string':name=string(key)
                else:return None
                if not name or chr(92) in name:return None
                if name=='method':
                    verb=string(child.child_by_field_name('value')).upper()
                    if verb.lower() not in HTTP:return None
                    methods.append(verb)
            return methods[0] if len(methods)==1 else 'GET' if not methods else None
        def parts(n):
            if not n:return ()
            if n.type in {'identifier','property_identifier','this','super'}:return (val(n),)
            if n.type in {'member_expression','optional_chain'}:
                lhs=parts(n.child_by_field_name('object'));rhs=n.child_by_field_name('property')
                return (*lhs,val(rhs)) if lhs and rhs else ()
            return ()
        def path_value(n,depth=0):
            if n is None or depth>12:return ''
            v=string(n)
            if v:return v
            if n.type=='template_string':
                return ''.join(val(c) if c.type=='string_fragment' else '*' for c in n.named_children)
            if n.type=='binary_expression':
                a=n.child_by_field_name('left');b=n.child_by_field_name('right')
                if a and b and text[a.end_byte:b.start_byte].decode().strip()=='+':
                    return (path_value(a,depth+1) or '*')+(path_value(b,depth+1) or '*')
            return ''
        scan=Scan(path,'javascript')
        stack=[(tree.root_node,mod)]
        seen=0
        while stack:
            n,scope=stack.pop()
            seen+=1;self.syntax_nodes+=1
            if seen>MAX_FILE_NODES or self.syntax_nodes>MAX_SYNTAX_NODES:raise Limit('syntax-node limit')
            typ=n.type
            if typ in {'function_declaration','generator_function_declaration','class_declaration','method_definition','interface_declaration','type_alias_declaration','enum_declaration'}:
                name=val(n.child_by_field_name('name'))
                if name:
                    parent=self.nodes[scope];name=name if parent.kind=='module' else parent.name+'.'+name
                    kind='class' if typ=='class_declaration' else 'type' if typ in {'interface_declaration','type_alias_declaration','enum_declaration'} else 'method' if typ=='method_definition' else 'function'
                    header=n.child_by_field_name('body')
                    signature=text[n.start_byte:header.start_byte].decode('utf-8') if header else val(n)
                    exported=bool(n.parent and n.parent.type=='export_statement' and text[n.parent.start_byte:n.start_byte].strip().startswith(b'export default'))
                    body_hash=digest(signature+'|'+repr([val(c) for c in header.named_children if c.type!='method_definition'])) if kind=='class' and header else digest(val(n))
                    scope=self.add_node(path,name,kind,n.start_point.row+1,n.end_point.row+1,scope,digest(signature),body_hash,exported)
            elif typ=='variable_declarator':
                name_node=n.child_by_field_name('name');value=n.child_by_field_name('value')
                if name_node and name_node.type=='identifier':
                    name=val(name_node)
                    if value and value.type in {'arrow_function','function_expression','generator_function'}:
                        parent=self.nodes[scope];qualified=name if parent.kind=='module' else parent.name+'.'+name
                        header=value.child_by_field_name('body')
                        signature=text[value.start_byte:header.start_byte].decode('utf-8') if header else val(value)
                        scope=self.add_node(path,qualified,'function',n.start_point.row+1,n.end_point.row+1,scope,digest(signature),digest(val(n)))
                    else:scan.shadows[scope].add(name)
            elif typ in {'formal_parameters','parameters'}:
                for p in n.named_children:
                    name=p if p.type=='identifier' else p.child_by_field_name('pattern') or p.child_by_field_name('name')
                    if name and name.type=='identifier':scan.shadows[scope].add(val(name))
            elif typ in {'import_statement','export_statement'}:
                source=string(n.child_by_field_name('source'))
                if source:
                    scan.imports.append(Import(scope,n.start_point.row+1,source,None,None,language='javascript'))
                    for clause in n.named_children:
                        if clause.type=='import_clause':
                            for part in clause.named_children:
                                if part.type=='identifier':scan.imports.append(Import(scope,n.start_point.row+1,source,'default',val(part),language='javascript'))
                                elif part.type=='namespace_import':
                                    alias=next((val(c) for c in part.named_children if c.type=='identifier'),None)
                                    if alias:scan.imports.append(Import(scope,n.start_point.row+1,source,None,alias,language='javascript'))
                                elif part.type=='named_imports':
                                    for spec in part.named_children:
                                        if spec.type!='import_specifier':continue
                                        name=val(spec.child_by_field_name('name'));alias=val(spec.child_by_field_name('alias')) or name
                                        if name:scan.imports.append(Import(scope,n.start_point.row+1,source,name,alias,language='javascript'))
            elif typ=='call_expression':
                f=n.child_by_field_name('function');ps=parts(f)
                attr=ps[-1] if ps else val(f.child_by_field_name('property')) if f else ''
                args=n.child_by_field_name('arguments')
                arglist=args.named_children if args else []
                route=None
                if attr in HTTP and arglist:
                    p=_route_path(path_value(arglist[0]));route=(attr.upper(),p) if p else None
                if ps in {('fetch',),('window','fetch'),('globalThis','fetch')} and arglist and len(arglist)<=2:
                    p=_route_path(path_value(arglist[0]))
                    method=fetch_method(arglist[1] if len(arglist)==2 else None)
                    if p and method:route=(method,p)
                if attr=='api' and arglist:
                    p=_route_path(path_value(arglist[0]));method=string(arglist[1]).upper() if len(arglist)>1 else 'GET'
                    if p and method.lower() in HTTP:route=(method,p if p.startswith('/api/') else '/api'+p)
                if attr=='require' and arglist and string(arglist[0]):
                    scan.imports.append(Import(scope,n.start_point.row+1,string(arglist[0]),None,None,language='javascript'))
                if attr in {'test','it'} and is_test(path) and arglist:
                    parent=self.nodes[scope];name='test@'+str(n.start_point.row+1)
                    if parent.kind!='module':name=parent.name+'.'+name
                    scope=self.add_node(path,name,'test',n.start_point.row+1,n.end_point.row+1,scope,'',digest(val(n)))
                scan.calls.append(Call(scope,n.start_point.row+1,ps,attr,route))
            for child in reversed(n.named_children):stack.append((child,scope))
        return scan

    def _edge(self,source,target,path,line,kind,confidence,reason):
        if source==target:return
        key=(source,target,path,line,kind)
        if key in self._edge_set:return
        if len(self.edges)>=MAX_EDGES:
            self.limited=True;return
        self._edge_set.add(key)
        self.edges.append(Edge(source,target,path,line,kind,confidence,reason))

    def _scope_chain(self,scope):
        while scope:
            yield scope
            scope=self.nodes[scope].parent

    def _module_ids(self,name):
        return sorted(set(self.py_modules.get(name,())))

    def _python_import(self,path,i):
        module=i.module
        if i.relative:
            own=_python_module(path)
            package=own.split('.') if path.endswith('/__init__.py') or path=='__init__.py' else own.split('.')[:-1]
            if i.relative>len(package)+1:return [],[]
            prefix=package[:len(package)-i.relative+1]
            module='.'.join([*prefix,*([module] if module else [])])
        modules=self._module_ids(module)
        members=[]
        if i.member:
            # from package import submodule, or from module import declaration.
            child=self._module_ids((module+'.' if module else '')+i.member)
            members.extend(child)
            for mod in modules:
                members.extend(self.by_file_name.get((self.nodes[mod].path,i.member),[]))
        else:
            members.extend(modules)
        return sorted(set(modules+[m for m in members if self.nodes[m].kind=='module'])),sorted(set(members))

    def _js_import(self,path,i):
        if not i.module.startswith(('./','../')) or '\\' in i.module or '\x00' in i.module:return [],[]
        target=posixpath.normpath(posixpath.join(posixpath.dirname(path),i.module))
        if target.startswith('../') or target.startswith('/'):return [],[]
        candidates=[target]
        base,ext=posixpath.splitext(target)
        if not ext:
            candidates += [target+e for e in sorted(JS_EXT)] + [target+'/index'+e for e in sorted(JS_EXT)]
        elif ext in {'.js','.jsx','.mjs','.cjs'}:
            candidates += [base+e for e in ('.ts','.tsx','.mts','.cts')]
        modules=sorted(set(self.modules[x] for x in candidates if x in self.modules))
        members=[]
        if i.member:
            for mod in modules:
                p=self.nodes[mod].path
                if i.member=='default':
                    members.extend(self.by_default_path.get(p,()))
                else:members.extend(self.by_file_name.get((p,i.member),[]))
        else:members=modules[:]
        return modules,sorted(set(members))

    def _local(self,scope,name):
        node=self.nodes[scope]
        prefix='' if node.kind=='module' else node.name+'.'
        return self.by_file_name.get((node.path,prefix+name),[])

    def _hint_members(self,scope,hint,attr):
        if not hint:return []
        result=[]
        for s in self._scope_chain(scope):
            aliases=self.aliases.get(s,{}).get(hint[0],[])
            ids=aliases or self._local(s,hint[0])
            if ids:
                for id in ids:
                    n=self.nodes[id];name='.'.join((*hint[1:],attr))
                    if n.kind!='module':name=n.name+'.'+name
                    result.extend(self.by_file_name.get((n.path,name),[]))
                break
        return sorted(set(result))

    def _call_targets(self,scan,call):
        path=scan.path
        ps=call.parts
        if call.receiver:
            ids=self._hint_members(call.scope,call.receiver,call.attr)
            if ids:return ids,'candidate','constructor-shaped receiver; runtime type uncertain'
        if len(ps)>=2:
            for scope in self._scope_chain(call.scope):
                hint=scan.types.get((scope,ps[0]))
                if hint and len(ps)==2:
                    ids=self._hint_members(call.scope,hint,ps[-1])
                    if ids:return ids,'candidate','annotation or constructor assignment; runtime type uncertain'
                if ps[0]=='self' and len(ps)==3:
                    hint=scan.attr_types.get((scope,ps[1]))
                    if hint:
                        ids=self._hint_members(call.scope,hint,ps[-1])
                        if ids:return ids,'candidate','annotated instance field; runtime type uncertain'
        if ps:
            root=ps[0];rest=ps[1:]
            # Explicit same-class textual method reference; dynamic dispatch is possible.
            if root in {'self','cls','this','super'} and rest:
                for scope in self._scope_chain(call.scope):
                    n=self.nodes[scope]
                    if n.kind=='class':
                        ids=self.by_file_name.get((path,n.name+'.'+'.'.join(rest)),[])
                        if ids:return ids,'candidate','same-class attribute; runtime dispatch unknown'
                        break
            for scope in self._scope_chain(call.scope):
                if self.nodes[scope].kind=='class' and scope!=call.scope:
                    continue
                if root in scan.shadows.get(scope,()):
                    break
                aliases=self.aliases.get(scope,{}).get(root,[])
                if aliases:
                    result=[]
                    for alias in aliases:
                        if not rest:result.append(alias)
                        else:
                            target=self.nodes[alias]
                            qual='.'.join(rest) if target.kind=='module' else target.name+'.'+'.'.join(rest)
                            result.extend(self.by_file_name.get((target.path,qual),[]))
                    result=sorted(set(result))
                    if result:return result,'resolved' if len(result)==1 and len(aliases)==1 else 'candidate','explicit import reference'
                    break
                ids=self._local(scope,root)
                if ids:
                    result=[]
                    for alias in ids:
                        if not rest:result.append(alias)
                        else:
                            target=self.nodes[alias]
                            result.extend(self.by_file_name.get((target.path,target.name+'.'+'.'.join(rest)),[]))
                    if result:return sorted(set(result)),'resolved' if len(result)==1 else 'candidate','lexical declaration reference'
                    break
        # A name-only member match is never presented as a resolved call.
        if call.attr and call.attr not in {'get','set','add','remove','open','close','read','write','print','map','filter','post','delete','json','format','split','join','append','update','len','range','str','int','bool'}:
            ids=self.by_name.get(call.attr,[])
            if ids:return ids,'candidate','name match only; receiver or scope unresolved'
        return [],'candidate','unresolved'

    def _resolve(self):
        for scan in self.scans:
            for method,route,target,line in scan.routes:
                if len(self.routes[method])<500:
                    self.routes[method].append((route,target,line))
                    self.routes_by_target[target].append((method,route))
                else:self.limited=True
            for i in scan.imports:
                modules,members=self._python_import(scan.path,i) if i.language=='python' else self._js_import(scan.path,i)
                if not modules and not members:
                    self.unresolved_imports+=1;continue
                if len(modules)>MAX_CANDIDATES or len(members)>MAX_CANDIDATES:
                    self.ambiguous_imports+=1;self.limited=True
                if i.alias and members:
                    aliases=self.aliases[i.scope][i.alias]
                    # Preserve ambiguity without accumulating an unbounded
                    # list for repeated imports into the same local name.
                    for x in members:
                        if x in aliases:continue
                        if len(aliases)>=MAX_CANDIDATES+1:
                            self.limited=True
                            break
                        aliases.append(x)
                for mod in modules[:MAX_CANDIDATES]:
                    self._edge(i.scope,mod,scan.path,i.line,'import','resolved' if len(modules)==1 else 'candidate','internal module import' if len(modules)==1 else 'ambiguous module import')
                if i.member:
                    for m in members[:MAX_CANDIDATES]:
                        if self.nodes[m].kind!='module':self._edge(i.scope,m,scan.path,i.line,'import-symbol','resolved' if len(members)==1 else 'candidate','named import reference')
        for scan in self.scans:
            for call in scan.calls:
                targets,confidence,reason=self._call_targets(scan,call)
                if not targets:self.unresolved_calls+=1
                if len(targets)>MAX_CANDIDATES:
                    self.ambiguous_calls+=1;self.limited=True
                if len(targets)<=MAX_CANDIDATES:
                    for target in targets:
                        self._edge(call.scope,target,scan.path,call.line,'call',confidence,reason)
                        if self.nodes[target].kind=='class':
                            cls=self.nodes[target]
                            ctor='__init__' if scan.language=='python' else 'constructor'
                            for constructor in self.by_file_name.get((cls.path,cls.name+'.'+ctor),[])[:MAX_CANDIDATES]:
                                self._edge(call.scope,constructor,scan.path,call.line,'call','candidate','constructor declaration; runtime dispatch unknown')
                        if (scan.language=='python' and confidence=='resolved' and len(targets)==1
                            and call.positional is not None and self.nodes[target].parameters is not None):
                            if len(self.call_shapes)<MAX_EDGES:
                                self.call_shapes.append((Edge(call.scope,target,scan.path,call.line,'call',confidence,reason),call.positional,call.keywords))
                            else:self.limited=True
                if call.route:
                    method,route=call.route
                    candidates=[(p,t) for p,t,_ in self.routes.get(method,()) if _route_matches(route,p)]
                    if len(candidates)<=MAX_CANDIDATES:
                        for p,target in candidates:self._edge(call.scope,target,scan.path,call.line,'route','candidate','matching HTTP method and route template; runtime dispatch unknown')
                    else:self.ambiguous_routes+=1;self.limited=True

    def diagnostics(self):
        return {'supported_files':len(self.modules),'parsed_files':len(self.scans),'unsupported_files':self.unsupported_count,
                'skipped_count':self.skipped_count,'skipped':self.skipped,'unresolved_calls':self.unresolved_calls,
                'unresolved_imports':self.unresolved_imports,'ambiguous_calls':self.ambiguous_calls,
                'ambiguous_imports':self.ambiguous_imports,'ambiguous_routes':self.ambiguous_routes,'nodes':len(self.nodes),'edges':len(self.edges),
                'limited':self.limited}
