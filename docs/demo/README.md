# Try Change Guard without installing RepoLens

Choose English (`index.html`) or Russian (`ru.html`) in this directory.
Download both files from the repository's raw-file download controls,
or get them in the v0.4.0 prebuilt release ZIP under `docs/demo/`, and
open either one in your browser. GitHub's file viewer previews HTML as
source, so open the downloaded file locally; no public demo deployment
is implied.

The page provides two **real, precomputed** results from the actual
analyzer and bundled synthetic files:

- Original → broken: the required parameter `priority` is missing at
  the unchanged call on `service.py:4`. Expand test paths and edge witnesses.
- Original → repaired: the caller passes `priority="normal"`. The same
  supported check no longer flags a mismatch, but tests remain unrun.

There is no backend, JavaScript, external font, analytics or background
network request. Clicked GitHub links are normal external navigation.
It cannot analyze new projects: install the free local app to do that.

Rebuild or check it after changing the example or analyzer:

    python scripts/build_demo.py
    python scripts/build_demo.py --check

Run it through the browser integration:

    python tests/browser_smoke_demo.py

Only the bundled synthetic fixtures are used by the generator. No user
workspace is written to the static page.

---

**По-русски:** скачай `index.html` и `ru.html`, открой `ru.html` в браузере.
Ни модели, ни сервера не требуется. Это реальные заранее вычисленные
результаты двух синтетических примеров, а не онлайн-анализатор. Для своих
репозиториев установи приложение. Тесты примера не запускались.

## Maintainer-only public hosting (optional)

After explicit approval, configure GitHub Pages to use GitHub Actions in
repository settings, then manually run **Publish synthetic walkthrough**
from main and verify the resulting deployment URL. The workflow checks both
reports against the engine and uploads only the two reviewed HTML files and
an empty `.nojekyll`; it does not deploy the local server, repository files,
or user data. It never runs automatically on ordinary pushes. Do not claim
the site exists before a successful deployment.
