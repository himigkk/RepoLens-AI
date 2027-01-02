"""Static demo must stay tied to actual engine results, not hand-authored claims."""
import unittest
from html.parser import HTMLParser
from pathlib import Path
from scripts.build_demo import reports, render, ROOT


class PageParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.tags=[]
        self.ids=set()
        self.links=[]

    def handle_starttag(self,tag,attrs):
        self.tags.append(tag)
        attrs=dict(attrs)
        if 'id' in attrs:
            self.ids.add(attrs['id'])
        if tag=='a':
            self.links.append(attrs['href'])
        if 'src' in attrs:
            raise AssertionError('No automatic resource loads')


class WalkthroughTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.broken,cls.fixed=reports()

    def test_real_reports_and_repaired_caller(self):
        self.assertEqual(self.broken['summary']['contract_mismatches'],1)
        self.assertEqual(self.fixed['summary']['contract_mismatches'],0)
        self.assertEqual(self.broken['before']['fingerprint'],self.fixed['before']['fingerprint'])
        self.assertNotEqual(self.broken['after']['fingerprint'],self.fixed['after']['fingerprint'])
        self.assertEqual(self.broken['contract_mismatches'][0]['call']['path'],'service.py')
        self.assertEqual(self.broken['contract_mismatches'][0]['call']['line'],4)
        self.assertTrue(all(x['status']=='not run' for r in (self.broken,self.fixed) for x in r['tests']))

    def test_checked_in_html_exact_and_no_active_content(self):
        for lang,name in [('en','index.html'),('ru','ru.html')]:
            page=render(self.broken,self.fixed,lang)
            self.assertEqual((ROOT/'docs/demo'/name).read_text(encoding='utf-8'),page)
            self.assertIn("default-src 'none'",page)
            parser=PageParser(); parser.feed(page)
            self.assertFalse(set(parser.tags)&{'script','iframe','form','img','object','embed','link'})
            self.assertEqual(len([x for x in parser.links if x.startswith('https://')]),3)
            for href in parser.links:
                if href.startswith('#'): self.assertIn(href[1:],parser.ids)
            self.assertIn(self.broken['after']['fingerprint'],page)
            self.assertIn(self.fixed['after']['fingerprint'],page)
            self.assertIn('priority=&quot;normal&quot;',page)


if __name__=='__main__':
    unittest.main()
