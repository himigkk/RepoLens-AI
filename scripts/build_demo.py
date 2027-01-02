"""Generate a zero-install walkthrough from only the bundled synthetic fixtures.

The page is not a live analyzer: it presents the real engine's precomputed
results. No external resources, scripts, user repository data or network calls.
"""
from __future__ import annotations

import argparse
from html import escape
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from repolens.change_guard import compare_isolated, local_snapshot

STYLE = """
*{box-sizing:border-box}html{scroll-behavior:smooth;scroll-padding-top:20px}
:root{color-scheme:dark;--bg:#0b1120;--panel:#131e30;--edge:#283950;--text:#e7edf5;--muted:#a9bbd0;--accent:#8be4c1;--warn:#ffd19b;--green:#a6e3a1}
body{background:var(--bg);color:var(--text);font:16px/1.6 system-ui,sans-serif;margin:0}
main,header,footer{max-width:1080px;margin:auto;padding:28px 28px}
nav{display:flex;justify-content:space-between;align-items:center;gap:14px;flex-wrap:wrap}
a{color:var(--accent);text-decoration:none}a:hover{text-decoration:underline}a:focus-visible,summary:focus-visible{outline:2px solid var(--accent);outline-offset:4px}
.brand{font-weight:750;letter-spacing:.03em}.brand small{font-weight:500;color:var(--muted)}
.hero{padding:42px 0 24px}h1{font-size:clamp(2rem,4.7vw,3.8rem);line-height:1.04;letter-spacing:-.045em;margin:19px 0;max-width:820px}h2{font-size:1.7rem;line-height:1.2;margin:0 0 12px}h3{margin:0 0 8px}p{margin:8px 0 16px}.muted{color:var(--muted)}
.pill,.label{display:inline-block;font-size:.78rem;line-height:1.4;border:1px solid var(--edge);border-radius:100px;padding:4px 11px;color:var(--muted);font-weight:650;letter-spacing:.035em}
.pill{color:var(--accent);border-color:#3e6e64}.cta{display:flex;gap:12px;flex-wrap:wrap;margin:24px 0}.btn{display:inline-flex;padding:10px 15px;align-items:center;font-weight:650;border:1px solid var(--edge);border-radius:8px;color:var(--text)}.btn.primary{background:var(--accent);color:#08241b;border-color:transparent}.section{border-top:1px solid var(--edge);padding:30px 0}
.card{background:var(--panel);border:1px solid var(--edge);border-radius:14px;padding:20px;min-width:0}.stats{display:grid;grid-template-columns:repeat(4,1fr);gap:10px;margin:18px 0}.metric{font-size:2rem;font-weight:760;line-height:1.1}.metric-title{font-size:.85rem;color:var(--muted)}
.warn{color:var(--warn)}.good{color:var(--green)}.grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:14px}.grid>*{min-width:0}.stack{display:flex;flex-direction:column;gap:14px}.code{background:#0b1423;border:1px solid var(--edge);border-radius:8px;font:13px/1.65 ui-monospace,monospace;overflow:auto;padding:12px;margin:8px 0}.line{display:block;white-space:pre}.num{display:inline-block;min-width:2.5ch;margin-right:12px;color:#91a5bf}
details{border:1px solid var(--edge);border-radius:10px;margin:10px 0;background:#101a2b}summary{cursor:pointer;padding:12px 14px;font-weight:650;overflow-wrap:anywhere}details>div{padding:0 14px 14px}code{font:13px/1.5 ui-monospace,monospace;overflow-wrap:anywhere}.flow{display:flex;flex-direction:column;gap:4px;align-items:stretch}.flow-item{border:1px solid var(--edge);border-radius:9px;padding:10px 13px;background:#101c2c}.arrow{color:var(--muted);text-align:center;font-size:.85rem;font-weight:650}.footer{border-top:1px solid var(--edge);color:var(--muted)}.timestamp{font-size:.85rem}.tagwarn{color:var(--warn);border-color:#856044}.taggood{color:var(--green);border-color:#4b6b56}
@media (max-width:650px){main,header,footer{padding:18px}.hero{padding:24px 0 12px}.stats{grid-template-columns:repeat(2,1fr)}.grid{grid-template-columns:minmax(0,1fr)}.card{padding:14px}h1{font-size:2.45rem}}
@media(prefers-color-scheme:light){:root{color-scheme:light;--bg:#f4f7fa;--panel:#fff;--edge:#c9d6e0;--text:#14253b;--muted:#43586e;--accent:#00634c;--warn:#9b4c00;--green:#226537}.btn.primary{color:#fff}.code,details,.flow-item{background:#eff4f7}.num{color:#52718a}}
"""
LINK = "https://github.com/himigkk/RepoLens-AI"
FEEDBACK = LINK + "/issues/new?template=first_use_feedback.yml"


def text(en, ru, lang):
    return escape(ru if lang == "ru" else en)


def lines(rows):
    return '<div class="code" role="region" aria-label="Source lines">' + ''.join(
        f'<span class="line"><span class="num">{int(row["line"])}</span>{escape(row["text"])}</span>'
        for row in rows
    ) + '</div>'


def node_label(node):
    return escape(f'{node["path"]}:{node["start"]} · {node["name"]}')


def edge_label(edge, lang):
    conf = text("Static resolved", "Статическая связь", lang) if edge["confidence"] == "resolved" else text("Candidate", "Кандидат", lang)
    kind = {"call": text("call", "вызов", lang), "route": text("HTTP route", "HTTP-маршрут", lang), "import-symbol": text("import", "импорт", lang)}.get(edge["kind"], escape(edge["kind"]))
    return f'{conf} · {kind} · {escape(edge["path"])}:{int(edge["line"])}'


def witness(edge, lang):
    return f'<details><summary>{edge_label(edge, lang)}</summary><div><p class="muted">{escape(edge["reason"])}</p>{lines(edge["excerpt"])}</div></details>'


def card_metrics(report, lang):
    s = report["summary"]
    metrics = [
        ("changed_files", "Changed files", "Изменённые файлы", ""),
        ("contract_mismatches", "Call mismatch candidates", "Несовместимые вызовы", "warn" if s["contract_mismatches"] else "good"),
        ("impacted_nodes", "Affected graph nodes", "Связанные элементы", ""),
        ("test_candidates", "Test candidates · not run", "Кандидаты тестов · не запущены", ""),
    ]
    return '<div class="stats">'+''.join(f'<div class="card"><div class="metric {color}">{int(s[key])}</div><div class="metric-title">{text(en,ru,lang)}</div></div>' for key,en,ru,color in metrics)+'</div>'


def changed_cards(report, lang):
    items=[]
    for changed in report["changed_files"]:
        if not changed["hunks"]:
            continue
        cards=[]
        for hunk in changed["hunks"]:
            cards.append(f'<div class="grid"><div><span class="label">{text("Before", "До",lang)}</span>{lines(hunk["old"])}</div><div><span class="label">{text("After", "После",lang)}</span>{lines(hunk["new"])}</div></div>')
        items.append(f'<div class="card"><h3><code>{escape(changed["path"])}</code></h3>{"".join(cards)}</div>')
    return '<div class="stack">' + ''.join(items) + '</div>' if len(items)>1 else ''.join(items)


def test_paths(report, lang):
    results=[]
    for item in report["tests"]:
        chain=item["chain"]
        if not chain:
            continue
        flow = []
        for i,edge in enumerate(reversed(chain)):
            if i==0:
                flow.append(f'<div class="flow-item"><code>{node_label(edge["to_node"])}</code></div>')
            flow.append(f'<div class="arrow">↑ {edge_label(edge,lang)}</div>')
            flow.append(f'<div class="flow-item"><code>{node_label(edge["from_node"])}</code></div>')
        results.append(f'<details><summary><code>{node_label(item["node"])}</code> · {text("not run","не запущен",lang)}</summary><div><div class="flow">{"".join(flow)}</div><p class="muted">{text("Arrows follow reverse static dependencies, not runtime order.","Стрелки показывают обратные статические зависимости, не порядок исполнения.",lang)}</p>{"".join(witness(e,lang) for e in chain)}</div></details>')
    return ''.join(results)


def render(broken, fixed, lang):
    t=lambda en,ru:text(en,ru,lang)
    other_link='ru.html' if lang=='en' else 'index.html'
    other_name='Русский' if lang=='en' else 'English'
    call_cards=''.join(f'<div class="card"><span class="label tagwarn">{t("Candidate mismatch","Кандидат несовместимости")}</span><h3>{escape(m["call"]["path"])}:{int(m["call"]["line"])}</h3><p>{t("The caller matched the old argument shape, but does not bind to the new declaration.","Вызов подходил старой форме аргументов, но не соответствует новой декларации.")}</p>{lines(m["call"]["excerpt"])}</div>' for m in broken["contract_mismatches"])
    version=escape(broken["version"])
    return f"""<!doctype html>
<html lang="{lang}"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'"><meta name="description" content="RepoLens AI Change Guard: precomputed, source-linked change analysis of a synthetic project."><title>RepoLens AI · Change Guard demo</title><style>{STYLE}</style></head>
<body><header><nav><span class="brand">◈ RepoLens <small>AI / v{version}</small></span><div><a href="{other_link}">{other_name}</a> · <a href="{LINK}">GitHub →</a></div></nav></header><main>
<div class="hero"><span class="pill">{t("MODEL-FREE · PRECOMPUTED WALKTHROUGH","БЕЗ МОДЕЛИ · ГОТОВЫЕ РЕЗУЛЬТАТЫ")}</span>
<h1>{t("See what a code change could break.","Посмотри, что может сломать изменение кода.")}</h1>
<p class="muted">{t("Explore two real static analyses from the bundled synthetic TaskFlow example. This page presents saved results, not a live analyzer. No account, model, installation or code execution is needed to explore it.","Изучи два реальных результата статического анализа встроенного примера TaskFlow. Здесь сохранённые результаты, а не работающий сервер-анализатор. Для просмотра не нужны аккаунт, модель, установка или запуск кода.")}</p>
<div class="cta"><a class="btn primary" href="#broken">{t("Explore the regression ↓","Изучить регрессию ↓")}</a><a class="btn" href="#repair">{t("See the repair →","Посмотреть исправление →")}</a></div>
</div>
<section class="section" id="broken"><span class="label tagwarn">{t("01 · Before → broken","01 · До → регрессия")}</span><h2>{t("A new required argument. An old caller.","Новый обязательный аргумент. Старый вызов.")}</h2>
{card_metrics(broken,lang)}
{changed_cards(broken,lang)}
<h3 style="margin-top:22px">{t("Why the analyzer flagged it","Почему анализатор отметил проблему")}</h3>
{call_cards}
</section>
<section class="section" id="paths"><span class="label">{t("02 · Evidence paths","02 · Цепочки доказательств")}</span><h2>{t("Follow the impact beyond the diff.","Проследи влияние за пределами diff.")}</h2><p class="muted">{t("Expand each candidate test to see the actual static path and exact source witnesses. These are suggestions, not tests run or coverage measured.","Открой каждый кандидат теста, чтобы увидеть статическую цепочку и точные фрагменты. Это предложения, а не запущенные тесты или измерение покрытия.")}</p>{test_paths(broken,lang)}</section>
<section class="section" id="repair"><span class="label taggood">{t("03 · Before → repaired","03 · До → исправление")}</span><h2>{t("Fix the caller. Compare again.","Исправь вызов. Сравни снова.")}</h2><p>{t("This second report was independently generated from the original baseline and a repaired fixture. The caller now supplies the required argument. No supported mismatch remains in this example; that is not proof the change is safe.","Второй отчёт отдельно сгенерирован из исходного снимка и исправленного примера. Вызов передаёт обязательный аргумент. В этом примере поддерживаемая проверка больше не находит несовместимости; это не доказывает безопасность изменения.")}</p>{card_metrics(fixed,lang)}{changed_cards(fixed,lang)}</section>
<section class="section"><h2>{t("What this does not prove","Чего это не доказывает")}</h2><p class="muted">{t("The engine can miss dynamic dispatch, generated or unsupported code, and unresolved imports. Static paths are not runtime traces. Neither demo ran tests. See test candidates and verify changes yourself.","Анализатор может пропустить динамические вызовы, сгенерированный или неподдерживаемый код, неразрешённые импорты. Статические цепочки не являются трассировкой исполнения. Тесты обоих примеров не запускались. Проверь изменения самостоятельно.")}</p>
<div class="card"><h3>{t("Reproduce the two results","Воспроизвести оба результата")}</h3><p class="muted">{t("In RepoLens v0.6.0 with Python dependencies installed:","В RepoLens v0.6.0 с установленными зависимостями Python:")}</p><div class="code">python -m repolens impact examples/change_guard/before examples/change_guard/after --format json<br>python -m repolens impact examples/change_guard/before examples/change_guard/fixed --format json</div><p class="timestamp">{t("Original baseline fingerprint","Отпечаток исходного снимка")}: <code>{escape(broken["before"]["fingerprint"])}</code><br>{t("Broken fingerprint","Отпечаток регрессии")}: <code>{escape(broken["after"]["fingerprint"])}</code><br>{t("Repaired fingerprint","Отпечаток исправления")}: <code>{escape(fixed["after"]["fingerprint"])}</code></p></div></section>
<section class="section"><h2>{t("Try RepoLens on your own code.","Попробуй RepoLens на своём коде.")}</h2><p>{t("Free, MIT-licensed, local-first. Change Guard runs without an LLM; optional code chat uses your local Ollama or compatible model. Python 3.11+ is required for the installed app.","Бесплатно, MIT, локальная обработка. Change Guard работает без языковой модели, а дополнительный чат использует локальную Ollama или совместимую модель. Для установленного приложения нужен Python 3.11+.")}</p><div class="cta"><a class="btn primary" href="{LINK}/releases">{t("View releases →","Версии на GitHub →")}</a><a class="btn" href="{FEEDBACK}">{t("Share test feedback →","Оставить отзыв о тесте →")}</a></div></section>
</main><footer class="footer">RepoLens AI · MIT · {t("Synthetic fixtures only. No analytics, scripts or external assets.","Только синтетические примеры. Без аналитики, скриптов и внешних ресурсов.")}</footer></body></html>"""


def reports():
    fixture=ROOT/"examples"/"change_guard"
    before=local_snapshot(fixture/"before","TaskFlow before")
    broken=compare_isolated(before,local_snapshot(fixture/"after","TaskFlow broken"))
    fixed=compare_isolated(before,local_snapshot(fixture/"fixed","TaskFlow repaired"))
    assert broken["summary"]["contract_mismatches"] == 1
    assert fixed["summary"]["contract_mismatches"] == 0
    return broken,fixed


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Assert checked-in demo matches current engine")
    args=parser.parse_args()
    broken,fixed=reports()
    dest=ROOT/"docs"/"demo"
    pairs={"index.html":render(broken,fixed,"en"),"ru.html":render(broken,fixed,"ru")}
    if args.check:
        for name,value in pairs.items():
            if (dest/name).read_text(encoding="utf-8")!=value:
                raise SystemExit(f"Demo out of date: {name}")
        print("Static demo is current")
    else:
        dest.mkdir(parents=True,exist_ok=True)
        for name,value in pairs.items():
            (dest/name).write_text(value,encoding="utf-8",newline="\n")
        print("Generated English and Russian demo from two actual comparisons")


if __name__=="__main__":
    main()
