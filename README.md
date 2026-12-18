# ML Compass Explorer

Compare six fictional models or 33 models from the [ML Compass paper](https://arxiv.org/abs/2512.23487). Explore how priorities, price sensitivity, budgets, and capability requirements change the choice. **Show frontier** under either catalogue reveals the capability curves and the cost envelope.

## Streamlit Community Cloud

1. Put this folder’s contents at the root of a new GitHub repository. Keep it private for review. Include the nested folders, especially `.streamlit`, `artifacts`, `scripts`, and `src`.
2. In [Community Cloud](https://share.streamlit.io/), choose **Create app** and select that repository and its branch.
3. Set the main file to `streamlit_app.py`. Choose Python **3.11** in **Advanced settings**. No secrets, API keys, or build command are required. Check app visibility before sharing.

[Streamlit hosting guide](https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/deploy)

## Local use

From this directory, use Python 3.11 in a fresh virtual environment.

```sh
python -m pip install -r requirements.txt
python check.py
python -m streamlit run streamlit_app.py --server.address 127.0.0.1
```

Open [localhost:8501](http://localhost:8501). The optional check verifies the ten saved inputs, two synthetic choices, seven HealthBench presets, and five frontier curves. Changing cost sensitivity from 1.1 to 2 in the example should switch B3 to A3.

CSV uploads are off by default. For trusted local data, start with `ML_COMPASS_ALLOW_UPLOADS=1 python -m streamlit run streamlit_app.py --server.address 127.0.0.1`. The Python server processes uploaded data. Use only nonsensitive files.

## Scope

The app uses frozen HealthBench estimates and the paper’s two-capability solver. New settings recompute fitted choices. They do not produce new held-out estimates. HealthBench solves can take several seconds. Use **Update plots** after changing settings. The examples do not offer clinical guidance.

The ten inputs comprise eight HealthBench structural files, equal-context target rows, and single-model evaluation rows. `inputs.json` records their SHA-256 hashes. The app requires no raw conversations, training data, or external inference. The software retains the original [MIT license](LICENSE).
