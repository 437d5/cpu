"""Generate a standalone documentation page from the project's README."""
from pathlib import Path
import re
import shutil
import unicodedata
import markdown

ROOT = Path(__file__).resolve().parent
source = (ROOT.parent / 'README.md').read_text()
source = re.sub(r'^## Оглавление\n.*?(?=^## Обзор)', '', source, flags=re.M | re.S)
source = re.sub(r'^# .*?\n', '', source, count=1)
source = re.sub(r'^Программный эмулятор.*?\n', '', source, count=1, flags=re.M)
source = re.sub(r'^---\s*$', '', source, flags=re.M)
source = re.sub(r'```mermaid.*?```', '<div class="pipeline"><span>01 <b>FETCH</b><small>Выборка команды</small></span><i>→</i><span>02 <b>DECODE</b><small>Разбор операнда</small></span><i>→</i><span>03 <b>EXECUTE</b><small>Выполнение операции</small></span></div>', source, flags=re.S)
source = re.sub(r'\$\$(.*?)\$\$', '<div class="formula">Result₃₂ = Σ A[i] × B[i]</div>', source, flags=re.S)
source = source.replace('$N$', 'N').replace('($N$)', '(N)').replace('$\\to$', '→')
def slugify(value, separator):
    value = unicodedata.normalize('NFKC', value).lower()
    return re.sub(r'[^\w-]+', separator, value, flags=re.U).strip(separator)

md = markdown.Markdown(extensions=['tables', 'fenced_code', 'toc'], extension_configs={'toc': {'slugify': slugify}})
body = md.convert(source)
body = re.sub(r'<h2 id="([^"]+)">(.*?)</h2>', r'</section><section id="\1"><h2>\2</h2>', body)
body = body.lstrip().removeprefix('</section>') + '</section>'
# Initial whitespace may precede the first section.
body = body.replace('</section><section', '<section', 1) if body.lstrip().startswith('</section>') else body
nav = ''.join(f'<a href="#{t["id"]}"><span>{i:02}</span>{t["name"]}</a>' for i,t in enumerate(md.toc_tokens,1))
html = (ROOT / 'template.html').read_text().replace('{{NAV}}', nav).replace('{{CONTENT}}',body)
out = ROOT / 'dist'
out.mkdir(exist_ok=True)
(out / 'index.html').write_text(html)
for asset in ('style.css', 'app.js', 'snake.html', 'snake.css', 'snake.js', 'emulator.html', 'emulator.css', 'emulator.js'):
    shutil.copyfile(ROOT / asset, out / asset)
shutil.copyfile(ROOT.parent / 'README.md', out / 'README.md')
for asset in ('main.py','emulator_gui.py','emulator_core.py'):
    shutil.copyfile(ROOT.parent / asset, out / asset)
print(f'Built {len(md.toc_tokens)} documentation sections → {out}')
