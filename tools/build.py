"""Builds WealthFlow from src/index.src.html.

    python3 tools/build.py

  site/                  -> the GitHub Pages app (index.html, manifest, service worker, icons)
  apps-script/Index.html -> the same app for the Apps Script project

Needs `npm install` once (Tailwind CSS compiler). The CSS is compiled and inlined, so the app
downloads no styling at startup. Font sizes follow --fs for the Text size setting.
"""
import re, subprocess, pathlib, shutil, hashlib

ROOT = pathlib.Path(__file__).resolve().parents[1]
SRC = ROOT / 'src' / 'index.src.html'
src = SRC.read_text(encoding='utf-8')

config = ROOT / 'tools' / 'tailwind.config.js'
config.write_text("""module.exports = {
  content: [require('path').join(__dirname, '..', 'src', 'index.src.html')],
  darkMode: 'class',
  theme: { extend: {
    fontFamily: { sans: ['Inter','system-ui','-apple-system','sans-serif'], display: ['Plus Jakarta Sans','Inter','system-ui','sans-serif'] },
    boxShadow: {
      xs: '0 1px 2px 0 rgba(15, 23, 42, 0.05)',
      soft: '0 2px 16px -2px rgba(15, 23, 42, 0.05), 0 1px 3px rgba(15, 23, 42, 0.03)',
      float: '0 10px 30px -6px rgba(0, 117, 235, 0.35)'
    } } }
};
""")
out_css = ROOT / 'tools' / '.built.css'
subprocess.run(['npx', 'tailwindcss', '-c', str(config), '-i', str(ROOT / 'tools' / 'in.css'), '-o', str(out_css), '--minify'],
               cwd=ROOT, check=True, capture_output=True)
css = out_css.read_text(encoding='utf-8')
out_css.unlink()
css = re.sub(r'font-size:([0-9.]+)(rem|px)', r'font-size:calc(\1\2*var(--fs,1))', css)
css = re.sub(r'line-height:([0-9.]+)(rem|px)', r'line-height:calc(\1\2*var(--fs,1))', css)

start = src.index('  <!-- Tailwind CSS -->')
end = src.index('  <!-- Chart.js for Interactive Financial Visuals -->')
assert 'cdn.tailwindcss.com' in src[start:end]
page = src[:start] + '  <!-- Styles: Tailwind CSS, precompiled and inlined (no download at startup) -->\n  <style>' + css + '</style>\n\n' + src[end:]
version = re.search(r"const APP_VERSION = '([^']+)'", page).group(1)

PWA_HEAD = """<link rel="manifest" href="manifest.webmanifest" />
  <link rel="icon" type="image/png" sizes="192x192" href="icons/icon-192.png" />
  <link rel="apple-touch-icon" href="icons/apple-touch-icon.png" />
  <meta name="application-name" content="WealthFlow" />"""

gas = page.replace('__BUILD_TARGET__', 'appsscript').replace('  <!--PWA_HEAD-->\n', '')
(ROOT / 'apps-script' / 'Index.html').write_text(gas, encoding='utf-8')

site = ROOT / 'site'
pages = page.replace('__BUILD_TARGET__', 'pages').replace('<!--PWA_HEAD-->', PWA_HEAD)
site.mkdir(exist_ok=True)
(site / 'index.html').write_text(pages, encoding='utf-8')
shutil.copytree(ROOT / 'pwa' / 'icons', site / 'icons', dirs_exist_ok=True)
shutil.copy(ROOT / 'pwa' / 'manifest.webmanifest', site / 'manifest.webmanifest')
digest = hashlib.sha256(pages.encode()).hexdigest()[:10]
sw = (ROOT / 'pwa' / 'sw.template.js').read_text(encoding='utf-8').replace('__CACHE_VERSION__', f"{version.split(' ')[0]}-{digest}")
(site / 'sw.js').write_text(sw, encoding='utf-8')
(site / '.nojekyll').write_text('')
print(f'Built WealthFlow {version}: site/ and apps-script/Index.html')
