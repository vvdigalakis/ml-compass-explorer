# ML Compass Explorer on GitHub Pages

The static site is in `docs/`. It runs entirely in the visitor’s browser. No Python service, database, hosting integration, API key or custom build workflow is needed. The original Streamlit entry point, environment, data and run instructions remain in place.

## Preview privately before merging

1. In your existing local clone of **ml-compass-explorer**, open a terminal. GitHub Desktop users can choose **Repository → Open in Terminal**.
2. Run `git status --short`. If it lists changes, save your work separately before switching branches.
3. Run the following commands from that folder.

   ```sh
   git fetch origin
   git switch codex/github-pages
   python3 -m http.server 8000 --bind 127.0.0.1 --directory docs
   ```

4. Open [the local preview](http://127.0.0.1:8000/). Only the files inside `docs/` are served. After merging you can run the same server on an updated `main`.
5. In the synthetic example, expand **Show frontier**. Change cost sensitivity from 1.1 to 2. The choice should switch from B3 to A3. In HealthBench select S4 and check that two models qualify. Under **My CSV**, download the example, import it, enter a cost unit, choose declared capability utility and confirm.
6. Press **Ctrl+C** in the terminal to stop. Use `git switch main` to return to the original branch.

## Publish only when approved

1. Review and merge the Pages pull request while the repository is private. Merging alone will not enable an unconfigured Pages site.
2. Decide on source visibility. GitHub Free supports Pages for public repositories. Making this standalone repository public exposes **the entire repository and history**, including Streamlit source, MIT license, model estimates and saved results. Only `docs/` becomes the website. If your plan supports Pages from private repositories you can keep the repository private. The website and delivered JavaScript and data are still public by default.
3. For the free public route, open **ml-compass-explorer → Settings → General → Danger Zone → Change repository visibility**. Choose **Make public** and confirm the repository name. Check that you are in the standalone repository.
4. Go to **Settings → Pages → Build and deployment → Source → Deploy from a branch**. Select **main** and **/docs**, then **Save**. Leave custom domain blank.
5. Wait for **Actions → pages build and deployment** to finish. Under **Settings → Pages** choose **Visit site**. The expected address is `https://vvdigalakis.github.io/ml-compass-explorer/`. Test it in a signed-out browser before sharing. GitHub advises allowing up to ten minutes for changes.
6. Future updates to `main` publish automatically. To take the site offline use **Settings → Pages → Unpublish site**. Repository visibility is separate.

GitHub Pages has [usage limits](https://docs.github.com/en/pages/getting-started-with-github-pages/github-pages-limits). This setup uses GitHub’s [branch publishing option](https://docs.github.com/en/pages/getting-started-with-github-pages/configuring-a-publishing-source-for-your-github-pages-site). There is no application compute bill or new third-party repository authorization.

## What to keep

Keep one standalone clone. The website and Streamlit share it. Keep the research repository separate. The previous installation ZIP and duplicate extracted copies are unnecessary once the clone is verified. Check for unique edits before any cleanup. No secrets, local CSVs or virtual environments belong in `docs/`. CSV processing is local to the tab. Downloaded results can include user-provided identifiers and scores.

## Reproduce the checks

Use Python 3.11 with the existing `requirements.txt` and Node.js (tested with 24). Node and the Python packages are only needed for validation and maintenance.

```sh
python check.py
python tools/build_pages.py --check
python tools/verify_pages.py
```

The builder verifies ten SHA-256 digests before recreating the browser data from the standalone inputs. Run `python tools/build_pages.py` without the flag only when intentionally refreshing the data. Review the diff and rerun the checks.

The verifier runs the site's JavaScript engine against Python and saved targets and rankings. It covers 100 synthetic, 41 HealthBench and 3 CSV cases. The 14 saved targets comprise seven equal-context presets with and without the joint hull. The standalone Python package lacks the optional `observed_hull_membership` helper. Its hull comparisons use saved targets. For independent Python hull solves, use the complete research environment and run `MLC_REFERENCE_SRC=/path/to/research/src python tools/verify_pages.py` with the research inputs available.

The browser uses a log-space multiplier for the synthetic ideal and a numerical search over HealthBench price intervals and feasible capability profiles. Tested residuals must be at most 10⁻⁸. Custom results are estimates, with no guarantee of global optimality or new held-out evidence. Two contexts (`simple` and `not-health-professional`) have zero fitted C2 slope. If all weight is on these contexts, the browser displays the highest feasible C2 at the chosen C1 and cost. Another optimizer may return a different C2 with the same objective. The verifier checks feasibility, C1, cost, utility and value in those cases and reports the C2 difference separately. CSV mode has no fitted continuous frontier.
