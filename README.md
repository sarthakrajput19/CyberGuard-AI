<div align="center">

# CyberGuard AI

**Network anomaly detection with a glowing dark and light dashboard**

An Isolation Forest behind a FastAPI backend, a Streamlit dashboard in front, a read-only collector for the real sockets of the computer it runs on, and a loader that can take a dataset from a file or from a website.

<picture>
  <img alt="CyberGuard AI overview page in dark mode and in light mode" src="docs/images/hero.png" width="100%">
</picture>

<p><b>Live demo:</b> <a href="https://cyberguard-ai-sarthak.streamlit.app">cyberguard-ai-sarthak.streamlit.app</a></p>

<p>
<a href="#at-a-glance">At a glance</a> &nbsp;·&nbsp;
<a href="#what-is-new-in-v331">What is new</a> &nbsp;·&nbsp;
<a href="#quick-start">Quick start</a> &nbsp;·&nbsp;
<a href="#screenshots">Screenshots</a> &nbsp;·&nbsp;
<a href="#diagrams">Diagrams</a> &nbsp;·&nbsp;
<a href="#load-data-from-a-file-or-a-website">Load data</a> &nbsp;·&nbsp;
<a href="#using-the-dashboard">Pages</a> &nbsp;·&nbsp;
<a href="#verification-status">Verification</a> &nbsp;·&nbsp;
<a href="#troubleshooting">Help</a>
</p>

<sub>Version 3.3.1 &nbsp;·&nbsp; Python 3.10 or newer &nbsp;·&nbsp; Open <a href="docs/guide.html"><code>docs/guide.html</code></a> in a browser for the interactive guide (GitHub shows it as source, so download or clone first).</sub>

</div>

The model tells you **how unusual** a record is compared with the data it was trained on. It does **not** tell you whether the traffic is malicious, and this project never calls a flagged record a confirmed attack.

---

## Find your way

| I want to... | Go to |
|---|---|
| Run it now | [Quick start](#quick-start) |
| See what it looks like | [Screenshots](#screenshots) |
| Understand how it fits together | [Diagrams](#diagrams) |
| Use a dataset from a website | [Load data from a file or a website](#load-data-from-a-file-or-a-website) |
| Know what is real and what is not | [What is real and what is not](#what-is-real-and-what-is-not) |
| See what was and was not tested | [Verification status](#verification-status) |
| Fix a problem | [Troubleshooting](#troubleshooting) |
| Explain the project in an interview | [Explaining the project](#explaining-the-project) |

## At a glance

| | |
|---|---|
| **Model** | scikit-learn Isolation Forest, unsupervised, 100 trees, contamination 0.10 |
| **Backend** | FastAPI with one JSON envelope for every answer, validated requests, read-only network collector |
| **Dashboard** | Streamlit, seven pages, **dark and light mode** with a switch at the top of every page |
| **Look** | Glowing gradient borders, a soft light inside every box and chart, glowing donuts, charts in ten colours, one palette that reaches contrast 4.5 or more in both modes |
| **Data in** | The server CSV, an uploaded CSV, or **a CSV downloaded from a web address** with column matching |
| **Honesty** | Flags are leads, not attacks. No accuracy is shown without verified labels. Live sockets are shown but never scored. |
| **Tests** | 361 passed and 3 skipped here, mypy clean, see [Verification status](#verification-status) for what could not run |

<p align="right"><a href="#cyberguard-ai">Back to top</a></p>

## What is new in v3.3.1

This release answers a screenshot of the real app in light mode: the chart text was too pale, the boxes looked flat, and the control row above the tables crowded together.

| You asked for | What changed |
|---|---|
| Lighting inside the boxes | Every card, panel, table and expander has a **soft emerald light in one corner and a violet light in the opposite corner**, plus a thin inner glow along the edge. The light slowly drifts across the border (a `sheen` animation). |
| Lighting inside the pie charts | Donuts get **three light rings outside and two inside**, drawn in each slice's own colour, so the whole donut glows. Every chart also sits on a faint radial light. |
| Lighting on the outer line of the boxes | The outer glow is **stronger and two-tone** (emerald and violet), and it is brighter on hover. Light mode has its own slightly softer values. |
| Refresh button and other overlapping items | Rows of controls now **wrap onto the next line** when a column gets narrower than 190 px, instead of pushing into the next column. |
| Found from your screenshot | Streamlit's default chart theme was **overriding the chart text colours**, which made axis labels and legends pale in light mode. Charts are now drawn with `theme=None` and explicit text colours. The selected radio dot also looked flat in light mode and was repainted. Bar charts now show **every label** (before, some were skipped). |

<details>
<summary><b>v3.3: what was asked for</b> (click to open)</summary>

| You asked for | What changed |
|---|---|
| Better borders on the boxes that hold text | Every card, panel, table, expander and the status bar has a **gradient border with a soft glow**. KPI cards also get a light that **orbits the border on hover**. |
| Dark mode and white mode, at the top | A **Dark / Light switch in the top bar of every page**. The choice follows you from page to page, and the charts and the clock follow it too. |
| Lit-up, colourful graphs | A ten-colour palette. Lines glow, single-series bars use several colours, donut slices are separated. In light mode every chart colour is swapped for a deeper twin so it stays readable on white. |
| A properly clear UI | Larger card labels and notes, long values such as `Server: network_traffic.csv` shrink and wrap instead of overflowing, and every text and background pair still reaches contrast 4.5 in both modes. |
| A dataset really taken from a website | **Traffic Explorer, Data & Model Information, Use your own data, From a website.** Paste an address, check the columns, press one button. See [Load data from a file or a website](#load-data-from-a-file-or-a-website). |
| An interactive README with screenshots and diagrams | This file, the interactive [`docs/guide.html`](docs/guide.html), 16 screenshots (8 pages, dark and light) and 10 diagrams. |

</details>

<details>
<summary><b>v3.2: a softer, more natural look</b> (click to open)</summary>

v3.2 changed how the dashboard looks and reads. The backend, the model and the API were unchanged.

| Area | Change |
|---|---|
| Colour | The graphite got a deep teal undertone, like dark water. Emerald and cyan stay the accents, amber means warning, red is kept for anomalies and High severity. |
| Atmosphere | A faint glow at the top corners, a frosted-glass header, thin themed scrollbars and a softer corner radius. |
| Overview welcome | A banner with a time-of-day greeting and one plain sentence about where things stand. It uses only the backend state and your latest scan, so it stays true during auto refresh. Flags are called flags or leads, never confirmed attacks. |
| Overview layout | Traffic chart beside the clock and calendar, three charts in one row, security events beside recent activity. |
| Cards | A thin accent line and a faint tint per card. The number of cards picks the column layout, so a row never ends with one lonely card. |
| Motion | Soft fades, gently pulsing status dots. All of it stops when the operating system asks for reduced motion. Metric cards are not animated, because auto refresh would make them flicker. |
| Charts | Smooth lines, rounded bars, separated donut slices. Cosmetic, with a fallback to the plain look. |

</details>

<details>
<summary><b>v3.1: UI and UX redesign</b> (click to open)</summary>

v3.1 redesigned the dashboard. The backend, the model and the ML workflow were unchanged apart from one real bug fix (see [The failing test, explained](#the-failing-test-explained)).

| Area | Change |
|---|---|
| Navigation | Seven full-width rows: Overview, Live Network, Traffic Explorer, Detection Center, Threat Analysis, Reports, Settings. The whole row is the click target. |
| Overview | Status bar, four live KPIs and four scan KPIs, traffic over time, normal vs anomalous, severity, protocol distribution, security events, recent activity, clock and calendar. |
| Live Network | Monitoring header, six metric cards, TCP vs UDP, connection states, sent and received, top remote ports, connection explorer. Real `psutil` data only. |
| Traffic Explorer | Filters, charts, a searchable and sortable paged table, and the Data & Model Information tab (file, model, evaluation, upload, validation report). |
| Detection Center | Dataset Scan, Manual Prediction and Model Evaluation tabs. Model result and rule severity stay separate. |
| Threat Analysis | Overview cards, severity and port charts, a searchable table of flagged records, an investigation panel. |
| Reports | Four report cards with Markdown and CSV, plus the complete summary. |
| Settings | Backend, model, dataset, monitoring and display preferences, all taking effect. |
| Clock and calendar | 12 or 24 hour clock, always six calendar rows, month navigation, a Today button, the last scan day marked. |

Earlier versions: v3.0 added the seven-page layout, the honest evaluation workflow and live monitoring. v2.0 was the first working version.

</details>

<p align="right"><a href="#cyberguard-ai">Back to top</a></p>

## Deploy on Streamlit Community Cloud

The hosted demo runs the dashboard and the API in one process: when nothing answers at the local `CYBERGUARD_API_URL`, the dashboard starts the FastAPI app with uvicorn in a background thread (`frontend/embedded_api.py`) and still talks to it over HTTP.

1. Sign in at [share.streamlit.io](https://share.streamlit.io) with GitHub.
2. **Create app** → repository `sarthakrajput19/CyberGuard-AI`, branch `main`, main file `frontend/dashboard.py`.
3. **Advanced settings** → Python 3.12. No secrets are needed.

On the hosted demo the Live Network page shows the sockets of the cloud container, not of your computer.

<p align="right"><a href="#cyberguard-ai">Back to top</a></p>

## Quick start

**Requirements:** Python 3.10 or newer (`py --version` on Windows).

- [ ] **1. Create a virtual environment and install packages** (Command Prompt)

```bat
cd CyberGuard-AI
py -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

PowerShell: activate with `.venv\Scripts\Activate.ps1`. If PowerShell blocks scripts, run `Set-ExecutionPolicy -Scope Process RemoteSigned` once in that window. On macOS or Linux the same commands work, with `python3 -m venv .venv` and `source .venv/bin/activate` (the project was built for Windows and only the Linux side of the collector was run).

- [ ] **2. Start the API** (terminal 1)

```bat
uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

The first start trains the model and saves it to `models\isolation_forest.joblib`. Later starts reuse it unless the dataset, the feature list, the hyperparameters, the preprocessing mode or the scikit-learn version changed. Interactive API docs: http://127.0.0.1:8000/docs

- [ ] **3. Start the dashboard** (terminal 2)

```bat
streamlit run frontend\dashboard.py
```

Open http://localhost:8501. Use the **Dark / Light** switch at the top right.

- [ ] **4. Run a scan.** Detection Center, Dataset Scan, **Run dataset scan**. The Overview, Threat Analysis and Reports pages fill in from it.

- [ ] **5. (Optional) Use your own data.** Traffic Explorer, Data & Model Information, **Use your own data**: upload a file or load one [from a website](#load-data-from-a-file-or-a-website).

- [ ] **6. (Optional) Run the tests**

```bat
pip install -r requirements-dev.txt
python -m pytest
```

Optional type check: `python -m mypy --ignore-missing-imports backend frontend`. The three `.bat` files in `scripts\` run steps 2, 3 and 6 if you prefer a double click. They expect the `.venv` from step 1.

To let Live Network resolve the names of system processes, start the API from a terminal opened with "Run as administrator". Everything else works without it, and the page says "Process info unavailable" instead of guessing.

<p align="right"><a href="#cyberguard-ai">Back to top</a></p>

## Screenshots

<details>
<summary><b>How these screenshots were made (please read)</b></summary>

I could not run the real Streamlit app in the build environment, so these are **previews**, not captures of a running app:

* Each page is plain HTML built from the project's **real stylesheet and real HTML builders**, drawn by headless Chrome at 1440 px wide.
* Every number is **real**: the dataset, the Isolation Forest, the scan and the rule severity come from the project's own code run on `data/network_traffic.csv` (150 rows, 15 flagged). The live sockets and counters come from the project's own collector.
* The sandbox was idle, so the live readings were taken while a **local loopback transfer** ran. That is why upload and download are identical in the traffic charts (loopback counts both directions) and why the rate is so even. Real traffic will look different.
* The **charts are SVG drawings** of those numbers in the dashboard's colours. They imitate the Plotly charts, they are not Plotly output. Earlier previews showed a glow on every bar and slice that real Plotly does not draw. That was removed. The donut light rings in these pictures follow the same geometry as the code in `frontend/theme.py`, but whether Plotly lines them up exactly was **not seen** with the real library.
* The **Streamlit widgets** (tabs, inputs, tables, expanders) are imitated with plain HTML. Streamlit's own widgets may look a little different.
* The website import screenshot ran the real `fetch`, `read_table` and `suggest_mapping` against a small local server that served the project's dataset with the column names changed.
* Socket addresses are hidden in the connection table.

To replace them with real captures, run the app and save your own screenshots over the files in `docs/images/screens/` with the same names.

</details>

Where the viewer supports it (GitHub does, as far as I know, but I could not check), each screenshot follows your dark or light setting. Otherwise you get the light version. Both modes are linked under each page.

### Overview

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/screens/overview-dark.png">
  <img alt="Overview page" src="docs/images/screens/overview-light.png" width="100%">
</picture>

Greeting and one-line status, a status bar, four live cards, four scan cards, the traffic chart beside the clock and calendar, then normal vs anomalous, threat severity, protocol distribution, security events and recent activity. [Dark](docs/images/screens/overview-dark.png) · [Light](docs/images/screens/overview-light.png)

<details>
<summary><b>Live Network</b></summary>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/screens/live-dark.png">
  <img alt="Live Network page" src="docs/images/screens/live-light.png" width="100%">
</picture>

Real sockets and counters read from the operating system: six cards, TCP vs UDP, connection states, sent and received, top remote ports and the connection explorer. [Dark](docs/images/screens/live-dark.png) · [Light](docs/images/screens/live-light.png)

</details>

<details>
<summary><b>Traffic Explorer: Explore Traffic</b></summary>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/screens/traffic-explore-dark.png">
  <img alt="Traffic Explorer, Explore Traffic tab" src="docs/images/screens/traffic-explore-light.png" width="100%">
</picture>

Summary cards, normal vs anomaly, top ports, connections vs failed connections, the distribution of one feature and the records table. [Dark](docs/images/screens/traffic-explore-dark.png) · [Light](docs/images/screens/traffic-explore-light.png)

</details>

<details>
<summary><b>Traffic Explorer: Data & Model Information, with the website import</b></summary>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/screens/traffic-data-dark.png">
  <img alt="Traffic Explorer, Data and Model Information tab with the From a website form" src="docs/images/screens/traffic-data-light.png" width="100%">
</picture>

The data source, the model, and the **From a website** form after a download: the file preview, the five features matched by name, the rounding option and the button that makes it the active dataset. [Dark](docs/images/screens/traffic-data-dark.png) · [Light](docs/images/screens/traffic-data-light.png)

</details>

<details>
<summary><b>Detection Center: Dataset Scan</b></summary>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/screens/detection-dark.png">
  <img alt="Detection Center, Dataset Scan tab" src="docs/images/screens/detection-light.png" width="100%">
</picture>

Result cards, the anomaly score distribution with the zero threshold, the severity of the flagged records and the scan results with the model prediction and the rule severity in separate columns. [Dark](docs/images/screens/detection-dark.png) · [Light](docs/images/screens/detection-light.png)

</details>

<details>
<summary><b>Threat Analysis</b></summary>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/screens/threats-dark.png">
  <img alt="Threat Analysis page" src="docs/images/screens/threats-light.png" width="100%">
</picture>

Flagged records by severity and port, every scanned record on one scatter plot, and a table that says why each record stands out. [Dark](docs/images/screens/threats-dark.png) · [Light](docs/images/screens/threats-light.png)

</details>

<details>
<summary><b>Reports</b></summary>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/screens/reports-dark.png">
  <img alt="Reports page" src="docs/images/screens/reports-light.png" width="100%">
</picture>

Four focused reports and the complete summary, each as Markdown plus the CSV behind it. [Dark](docs/images/screens/reports-dark.png) · [Light](docs/images/screens/reports-light.png)

</details>

<details>
<summary><b>Settings</b></summary>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/screens/settings-dark.png">
  <img alt="Settings page" src="docs/images/screens/settings-light.png" width="100%">
</picture>

Backend test, model details, monitoring and display preferences. [Dark](docs/images/screens/settings-dark.png) · [Light](docs/images/screens/settings-light.png)

</details>

<p align="right"><a href="#cyberguard-ai">Back to top</a></p>

## Diagrams

Every diagram is a plain SVG in `docs/images/diagrams/`, so you can open and edit it in any text editor.

### Architecture

![Architecture: browser, Streamlit dashboard, FastAPI backend, data, saved model and the operating system](docs/images/diagrams/architecture.svg)

The dashboard and the backend are two processes that talk over HTTP. The dashboard imports only the settings and the dataset validator, never the model. Only the backend reads the operating system's network tables.

### Data flow

![Data flow from the server CSV, an upload or a website, through validation and the scan, to every page](docs/images/diagrams/data-flow.svg)

Every dataset passes through the same validator. The model is trained on the server dataset only.

<details>
<summary><b>Request lifecycle: from a click to updated charts</b></summary>

![Request lifecycle of Run dataset scan](docs/images/diagrams/request-lifecycle.svg)

</details>

<details>
<summary><b>Machine learning pipeline</b></summary>

![Machine learning pipeline with and without labels](docs/images/diagrams/ml-pipeline.svg)

</details>

<details>
<summary><b>Model result and rule severity</b></summary>

![Two separate answers: the model flag and the rule severity](docs/images/diagrams/severity-rules.svg)

</details>

<details>
<summary><b>Loading a dataset from a website</b></summary>

![Eight steps from pasting an address to using the dataset](docs/images/diagrams/url-import.svg)

</details>

<details>
<summary><b>Page map</b></summary>

![The seven pages and the top bar](docs/images/diagrams/page-map.svg)

</details>

<details>
<summary><b>Theme system: dark, light and the glowing border</b></summary>

![Palette swatches for dark and light, chart colours and the glowing border recipe](docs/images/diagrams/theme-system.svg)

</details>

<details>
<summary><b>Project structure</b></summary>

![Folders and files](docs/images/diagrams/project-structure.svg)

</details>

<details>
<summary><b>What was tested and what was not</b></summary>

![Verification matrix](docs/images/diagrams/verification.svg)

</details>

<p align="right"><a href="#cyberguard-ai">Back to top</a></p>

## Load data from a file or a website

Open **Traffic Explorer, Data & Model Information, Use your own data**. There are two tabs.

**Upload a file.** A CSV of up to 25 MB.

**From a website.** Paste the address of a CSV file and press **Download and check**.

1. Paste an address. GitHub and Hugging Face file pages (`.../blob/...`) are turned into download links, and `https://` is added if you leave it out.
2. The file is downloaded and its columns are shown with a five row preview.
3. The five features are matched **by name**. Common names are recognised (for example `dst_port`, `Destination Port`, `src_bytes`, `dst_bytes`, `Total Length of Fwd Packets`, `num_failed_logins`). Anything not matched is left as `(none)` for you to choose. **Nothing is guessed.**
4. Choose the label column if the file has one, and which label values mean normal (default `normal, benign, 0`). Every other value counts as an anomaly.
5. Decide whether decimals are rounded to whole numbers. The model works on whole numbers. With rounding off, rows with decimals are rejected by the validator.
6. Press **Use this dataset**. The data goes through the same validator as an upload, becomes the active dataset for every page, and is scored by the deployed model. It does **not** retrain the model.

![Eight steps from pasting an address to using the dataset](docs/images/diagrams/url-import.svg)

<details>
<summary><b>What the download will and will not do (safety rules)</b></summary>

The dashboard runs on your computer, so the download must not become a way to reach things the website should not reach.

| Rule | Detail |
|---|---|
| Schemes | `http` and `https` only. No `ftp`, no `file`, no address with a user name or password in it. |
| Private targets | Addresses that resolve to this computer, a private network, a link-local address or a reserved range are **blocked**, and so is every redirect that leads there. A trusted local server can be allowed with `CYBERGUARD_ALLOW_PRIVATE_URLS=1`. |
| Size and time | At most 25 MB (checked while downloading), 5 seconds to connect, 25 seconds to read. |
| Redirects | At most 5, each one checked again. |
| Compression | gzip is unpacked, with the same 25 MB cap on the result. |
| Web pages | An HTML page is refused with a hint to open the file's Raw or Download link. |
| Rows | The first 100,000 rows are used, and the page says when the file was longer. |
| Login | Files that need a login are not supported, so a Kaggle download link will not work. |
| Header | The file needs a header row and at least two columns. Comma, semicolon, tab and pipe delimiters are detected. |

</details>

<details>
<summary><b>Public datasets, and what to expect from them</b></summary>

These pages were found on the web while writing this README. Read each page's own terms before using the data.

| Dataset | Where it is described | Notes |
|---|---|---|
| UNSW-NB15 | [research.unsw.edu.au/projects/unsw-nb15-dataset](https://research.unsw.edu.au/projects/unsw-nb15-dataset) | The project page lists training and testing CSV files and the four larger CSV files. It says free use for academic research is granted and commercial use must be agreed with the authors. |
| CIC-IDS2017 | [unb.ca/cic/datasets/ids-2017.html](https://www.unb.ca/cic/datasets/ids-2017.html) | Published by the Canadian Institute for Cybersecurity. Flow-level data with labels. |
| NSL-KDD | [unb.ca/cic/datasets/nsl.html](https://unb.ca/cic/datasets/nsl.html) | When this was written, that page said the dataset was not available at the moment. Third-party copies exist, but check their terms. Files without a header row are not accepted by the importer. |

**Be realistic about the match.** These datasets describe network flows with their own columns. None of them has exactly the five columns this project uses (`port`, `connections`, `bytes_sent`, `bytes_received`, `failed_connections`). The matcher recognises some names and leaves the rest for you. For header styles like the ones below, this is what the matcher picks on its own:

| Header style | Matched automatically | Left for you |
|---|---|---|
| `Destination Port`, `Total Length of Fwd Packets`, `Total Length of Bwd Packets`, `Label` | port, bytes sent, bytes received, label | connections, failed connections |
| `sbytes`, `dbytes`, `label` | bytes sent, bytes received, label | port, connections, failed connections |
| `src_bytes`, `dst_bytes`, `count`, `num_failed_logins`, `class` | bytes sent, bytes received, connections, failed connections, label | port |

Whether a column you pick **means the same thing** as the feature is your decision. A packet count is not a connection count. The model only ranks how unusual rows are within the data you give it, so a wrong choice gives a confident-looking but meaningless result. If a dataset has no honest equivalent for a feature, it is not a good fit for this project.

</details>

<details>
<summary><b>Optional label column</b></summary>

The model never sees labels. They are used only to measure it. Add one column named `label`, `is_anomaly`, `anomaly`, `target`, `class` or `attack` (case does not matter):

```csv
port,connections,bytes_sent,bytes_received,failed_connections,label
443,12,3400,5100,0,0
22,310,40,35,120,1
```

`0`, `normal`, `benign`, `false`, `no` mean normal. `1`, `anomaly`, `attack`, `malicious`, `true`, `yes` mean anomalous. Blank or unrecognised values are counted and excluded, never guessed. Use only labels you can verify. In the website import, the label column you choose is converted to 0 and 1 before this check, using the normal values you typed.

</details>

<p align="right"><a href="#cyberguard-ai">Back to top</a></p>

## What is real and what is not

| Topic | Status |
|---|---|
| Model | scikit-learn Isolation Forest, unsupervised. |
| Accuracy, precision, recall, F1 | Reported **only** when the dataset has a label column with enough verified labels, and only for rows the model never trained on or was tuned on. Otherwise the dashboard says that true accuracy cannot be established. |
| `anomaly_score` | The Isolation Forest decision function. Below 0 is flagged, lower is more isolated. **Not a probability and not a confidence.** |
| Severity (High / Medium / Low) | A separate rule on `failed_connections` (10 or more is High, 5 or more is Medium). It is **not** produced by the model and is always shown separately. |
| Anomaly count on the training data | About `contamination` (default 10 %) is flagged **by construction**. It is not a detection result. |
| `data/network_traffic.csv` | A **synthetic sample** made by `scripts/generate_sample_data.py`, with no labels. Replace it with your own data. |
| Live Network and the live cards on the Overview | Real sockets and counters read from the operating system. Nothing is simulated or invented. |
| Network traffic over time | Built only from real readings taken while the dashboard is open (each refresh adds one). The dataset has no timestamps, so it can never supply a time series. With fewer than two readings the chart says so instead of drawing anything. |
| Dataset KPIs on the Overview | Come from a scan you ran. Before a scan they show N/A. |
| Packet capture | **Not implemented.** |
| Bytes per connection, failed connections | **Not collectable** from the socket table (see [Network data](#how-network-data-is-collected)), so live data is not scored by the model. |
| Screenshots in this README | Previews with real numbers and imitated charts and widgets. See [Screenshots](#screenshots). |

<p align="right"><a href="#cyberguard-ai">Back to top</a></p>

## Using the dashboard

![The seven pages and the top bar](docs/images/diagrams/page-map.svg)

| Page | What it does |
|---|---|
| Overview | Status bar with the backend API, model, dataset and monitoring state and the last refresh time. **This computer, live:** network connections, established connections, traffic sent and received (interface counters since boot). **Dataset analysis:** records scanned, detected anomalies, high-severity alerts and anomaly rate, from a scan you ran. Charts: network traffic over time, normal vs anomalous, threat severity, protocol distribution, security events, and a recent activity table. Clock and calendar. |
| Live Network | Start or stop monitoring, Refresh now, interval, process-name lookup. Six cards (Established TCP, Listening TCP, UDP sockets, Total sockets, Bytes sent, Bytes received), TCP vs UDP, connection states, sent and received, top remote ports, per-interface counters, and the connection explorer. |
| Traffic Explorer | Tab **Explore Traffic**: filters, summary cards, normal vs anomaly split (from labels if the file has them, else from the latest scan), charts, a searchable and sortable paged table, CSV download. Tab **Data & Model Information**: file details, model details, evaluation status, **Use your own data** (upload or website) and the validation report. |
| Detection Center | Tab **Dataset Scan**: scan the active dataset, score distribution, severity chart, explorer. Tab **Manual Prediction**: five validated inputs, model output with a score gauge, rule severity, a percentile chart and a comparison table. Tab **Model Evaluation**: data checks and, with labels, precision and recall on held-out rows. |
| Threat Analysis | Flagged records by rule severity and port, a searchable and filterable table with reasons, an investigation panel for one record, and median feature differences between flagged and not flagged records. |
| Reports | Dataset summary, anomaly detection, threat analysis and network monitoring reports (Markdown plus CSV), and the complete summary. Downloads that need data are disabled until the data exists. |
| Settings | Backend URL and connection test, model details and retraining, dataset status, monitoring interval and process lookup, display preferences, and the session activity log. |

**Dark and Light.** The switch is at the top right of every page. The choice is kept in the browser session, so it survives changing page, but it is lost when the browser tab is refreshed, like the other display preferences.

**Datasets in use.** An upload or a downloaded file is kept for your session and used by every page until you remove it. It is scored by the deployed model, it does not retrain it. Invalid rows are counted by reason and excluded, never silently repaired.

## Labels and evaluation

The model never sees labels. They are used only to measure it.

![Machine learning pipeline with and without labels](docs/images/diagrams/ml-pipeline.svg)

<details>
<summary><b>What the Detection Center does, in order</b></summary>

1. **Data quality** for every dataset: blank cells, text in numeric columns, infinite values, ports outside 1 to 65535, negative values, non-integer values, duplicate rows and rows where failed connections exceed connections. Invalid rows are rejected and counted. Duplicates and the last case are reported but kept, because they can be legitimate.
2. **Distributions**: min, quartiles, 95th percentile, max, mean, standard deviation and the share of zeros for each feature, plus class balance when labels exist.
3. **Stability check**, no labels needed: the forest is trained on 80 % of the rows and the share flagged on the unseen 20 % is compared with the contamination setting, with a 95 % range for that sample size. This shows whether the model behaves consistently. It is **not** accuracy.
4. **Labelled evaluation**, only with at least 25 normal and 25 anomalous labelled rows:
   * Stratified split: 60 % train, 20 % validation, 20 % test.
   * Contamination (0.01, 0.02, 0.05, 0.10, 0.15, 0.20, 0.30 and the current value) and preprocessing (`none` or `log1p`) are chosen by validation F1. Ties prefer `none`, then the smaller contamination.
   * The forest is refitted on train plus validation and scored **once** on the untouched test split.
   * Reported: precision, recall, F1, accuracy, balanced accuracy, ROC AUC, average precision, the majority-class baseline accuracy, the confusion matrix and the class counts. A metric that cannot be computed is shown as "undefined", never as 0.
   * Warnings appear when the test split has fewer than 30 anomalies or when accuracy does not beat the always-predict-normal baseline.
5. **Without labels** the page states: "True accuracy cannot currently be established." and shows no accuracy, precision, recall or F1.

**Why contamination is tuned this way.** In Isolation Forest, contamination only moves the flag threshold: it is the percentile of the training scores that becomes the cut-off. The trees do not depend on it, so one fit serves the whole grid. A test verifies that this gives the same flags as `IsolationForest(contamination=c)` from scikit-learn.

**Why preprocessing is optional.** Scaling cannot change an Isolation Forest, because every split point is drawn uniformly between a feature's minimum and maximum. `log1p` is not a scaling, it changes the shape of skewed byte and count columns, so it can change results. It is therefore a switch, off by default, and it is compared on validation data only when labels exist. `port` is never transformed.

**Limits.** Unsupervised detectors rank unusual records, not malicious ones. Results depend on what "normal" looks like in the training data and on how many anomalies the test split holds. Small datasets give noisy metrics. The dashboard shows these limits next to the numbers.

</details>

![Two separate answers: the model flag and the rule severity](docs/images/diagrams/severity-rules.svg)

<p align="right"><a href="#cyberguard-ai">Back to top</a></p>

## Using the free NSL-KDD files

NSL-KDD (`KDDTrain+.txt`, `KDDTest+.txt`, free on Zenodo) is a cleaned copy of the KDD Cup 1999 network data with real attack labels. It does not have this project's five columns, so `scripts/prepare_nsl_kdd.py` converts it:

```
python scripts/prepare_nsl_kdd.py KDDTrain+.txt KDDTest+.txt
```

| Project column | Taken from NSL-KDD | Note |
| --- | --- | --- |
| `port` | `service` name | Well-known port of the service (http = 80, ssh = 22). Services without one (`private`, `other`, ICMP types) are dropped. `--unmapped placeholder` keeps them with codes from 60000, which are not real ports |
| `connections` | `count` | |
| `bytes_sent` | `src_bytes` | |
| `bytes_received` | `dst_bytes` | |
| `failed_connections` | `round(count x serror_rate)` | An approximation, not a measured count |
| `label` | attack name | 0 for `normal`, 1 for every attack |

NSL-KDD is about half attacks, but an Isolation Forest assumes anomalies are rare. The script therefore re-samples to 10,000 rows with 5 % attacks (`--rows`, `--anomaly-share`, `--seed`). Say this in any report. The output goes to `data/nsl_kdd_prepared.csv`. Use it with `CYBERGUARD_DATASET_PATH`, or upload it in the dashboard under "Use your own data", then run Detection Center and Model Evaluation.

## How the frontend and backend communicate

![Request lifecycle of Run dataset scan](docs/images/diagrams/request-lifecycle.svg)

The dashboard calls the API over HTTP using `frontend/api_client.py`. Every endpoint answers with the same envelope:

```json
{"success": true,  "data": { ... }, "error": null}
{"success": false, "data": null, "error": {"code": "validation_error", "message": "...", "details": [...]}}
```

| Endpoint | Purpose |
|---|---|
| `GET /health` | Liveness, `model_ready` and `max_batch_size` (the dashboard sizes its scan requests from it). Always answers while the process is up. |
| `GET /ready` | 200 only if predictions can be served, otherwise 503. |
| `POST /predict` | Score one record. |
| `POST /predict/batch` | Score up to `max_batch_size` records (default 5000, HTTP 413 above it). The dashboard sends up to 500 at a time and never more than the server accepts. |
| `GET /model/info` | Features, hyperparameters, preprocessing, training rows, dataset SHA-256. |
| `POST /model/train` | Retrain on the server dataset. Optional `contamination`, `n_estimators`, `preprocessing`. |
| `POST /model/evaluate` | Data checks and evaluation of the server dataset (no body) or of uploaded `records` with optional `labels`. Does not change the deployed model. 409 if the dataset is unusable, 413 above `CYBERGUARD_MAX_EVAL_ROWS`. |
| `GET /network/snapshot` | Read-only local sockets and interface counters. |

Example (PowerShell):

```powershell
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/predict -ContentType "application/json" `
  -Body '{"port":443,"connections":15,"bytes_sent":4500,"bytes_received":8200,"failed_connections":2}'
```

The prediction result has three parts: `record` (what was scored), `detection` (Isolation Forest only) and `rule_based` (threshold rule only).

The five feature names and their order are defined once in `backend/config.py` (`FEATURE_COLUMNS`). The Pydantic schema checks at import time that it matches, the model selects columns by name in that order, and the dashboard imports the same constant. The website import uses the same constant too.

## How network data is collected

`backend/network_collector.py` uses `psutil`, which on Windows queries the same TCP and UDP tables that `netstat` prints, and the system network interface counters. It is read-only: no packets are captured, nothing is sent, nothing is changed.

| Measured | Source | Notes |
|---|---|---|
| Local and remote address and port | `psutil.net_connections` | Remote fields are empty for listening and UDP sockets, never invented. |
| TCP state counts | `psutil.net_connections` | `ESTABLISHED` (active) is counted apart from `LISTEN` (waiting for connections). Other states are "transitional". |
| UDP sockets | `psutil.net_connections` | UDP is connectionless and has no state, so it is listed separately. |
| Owning process | `psutil.Process` | Depends on permissions. Unreadable names are shown as unavailable. |
| Bytes and packets, errors, drops | `psutil.net_io_counters` | **System-wide, cumulative since boot.** Rates come from two snapshots. They are not per connection. |

**Not collectable with this method** (Live Network says so on screen):

* Bytes sent or received per connection, port or process. `netstat -an` does not provide them either. They need packet capture or event tracing, which is not implemented.
* Failed connection attempts. A failed attempt leaves no socket behind. It would need firewall or security event logs, which are not implemented.
* Connections that open and close between two snapshots.

Because two of the five model features cannot be measured this way, a live snapshot is **not** passed to the model. Nothing is estimated and nothing is filled with zeros. Live Network separates three sources on screen: operating system sockets, interface counters, and dataset-based model predictions.

## Machine learning notes

* **Algorithm:** `IsolationForest(n_estimators=100, contamination=0.10, random_state=42)`, the original settings.
* **Input:** rows are validated (numeric, finite, integer-valued, within range) and cast to integers. The model always receives the same five columns in the same order.
* **Missing or invalid values:** training rows with such values are rejected and counted. API requests with such values are refused with HTTP 422. Nothing is imputed.
* **Score meaning:** below 0 means "flagged". It ranks records, it is not a probability, so the dashboard shows no confidence percentage.
* **Scores do not grow beyond the training range:** trees split only inside the range seen in training, so a value far above the training maximum scores like the maximum itself. A feature that was constant in training cannot make a record look anomalous.
* **Restart behaviour:** a model retrained from the dashboard is saved, but at the next API start it is replaced if its settings differ from the `CYBERGUARD_*` variables. To make a setting permanent, set the variable (for example `CYBERGUARD_CONTAMINATION=0.05`).
* **Saved model:** `models\isolation_forest.joblib` is a pickle written by this application. Only load model files you created yourself. Model files from v2.0 still load.

## Configuration

All optional. Set before starting the API or dashboard, for example `set CYBERGUARD_CONTAMINATION=0.05` (cmd) or `$env:CYBERGUARD_CONTAMINATION="0.05"` (PowerShell).

| Variable | Default | Meaning |
|---|---|---|
| `CYBERGUARD_DATASET_PATH` | `data/network_traffic.csv` | Training CSV. Relative paths are relative to the project folder. |
| `CYBERGUARD_MODEL_PATH` | `models/isolation_forest.joblib` | Saved model location. |
| `CYBERGUARD_CONTAMINATION` | `0.10` | Expected anomaly share, in (0, 0.5]. |
| `CYBERGUARD_N_ESTIMATORS` | `100` | Number of trees. |
| `CYBERGUARD_PREPROCESSING` | `none` | `none` or `log1p`. |
| `CYBERGUARD_RANDOM_STATE` | `42` | Seed. |
| `CYBERGUARD_MIN_TRAINING_ROWS` | `10` | Minimum valid rows to train. |
| `CYBERGUARD_MAX_BATCH_SIZE` | `5000` | Maximum records in one batch request. |
| `CYBERGUARD_MAX_EVAL_ROWS` | `100000` | Maximum rows for one evaluation (minimum 100). |
| `CYBERGUARD_LOG_LEVEL` | `INFO` | `DEBUG`, `INFO`, `WARNING`, `ERROR`. |
| `CYBERGUARD_API_URL` | `http://127.0.0.1:8000` | Where the dashboard finds the API. |
| `CYBERGUARD_EMBED_API` | `auto` | `auto` starts the API inside the dashboard process when nothing answers at a local `CYBERGUARD_API_URL` (used on Streamlit Community Cloud). `1` always tries, `0` never does. |
| `CYBERGUARD_ALLOW_PRIVATE_URLS` | unset | Set to `1` to let the website import download from this computer or a private network (a trusted local server). Off by default. Read by the dashboard process. |

## Design notes

![Palette swatches for dark and light, chart colours and the glowing border recipe](docs/images/diagrams/theme-system.svg)

* **One palette.** Every colour lives in `frontend/palette.py`, for both modes. The stylesheet writes a transparent palette colour as `~emerald/12~` (12 percent), which `build_css(mode)` turns into `rgba(...)`. A test checks that every colour in the stylesheet, the clock and the Streamlit theme file comes from the palette, that no colour reads as brown, and that every text and background pair reaches a WCAG contrast ratio of at least 4.5 in dark **and** light mode. Red is used only for anomaly and High severity meanings.
* **Dark and light.** `build_css(mode)` builds one stylesheet per mode from CSS variables. Streamlit's own widgets are drawn for the dark base theme in `.streamlit/config.toml`, so light mode adds explicit overrides for them, and the dataframe canvas is inverted and hue-rotated in light mode. The mode is held in the session key `pref_theme` and in module state, so the Plotly charts and the clock follow it.
* **Glowing borders.** A transparent border with two backgrounds: the card colour on the padding box and a gradient on the border box, plus a soft box shadow. KPI cards add a conic gradient on hover, animated with the registered property `--angle`. It stops when the operating system asks for reduced motion.
* **Charts.** Charts are drawn with `st.plotly_chart(theme=None)`, so Streamlit's own chart theme cannot override the text colours set here. Donuts get light rings made of extra pie traces. Colours are authored for dark mode. In light mode each one is swapped for a deeper twin (`LIGHT_SWAP`). The polish (spline lines, glow underlay, fills, unified hover, rounded bars, multi-colour bars, separated slices) is cosmetic and wrapped so a Plotly version that lacks an option falls back to the plain look.
* **Navigation:** seven real Streamlit buttons, one per page, each as wide as the sidebar, so the whole row is clickable. The active page uses a different widget key (`navactive_N` instead of `navitem_N`) and the stylesheet finds both through the `st-key-` class Streamlit adds to keyed elements. The theme switch works the same way (`themebtn_*` and `themeactive_*`).
* **Tables:** every explorer uses `frontend/explorer.py`. Search, sort and paging are pure functions in `analysis.py` with unit tests. Changing a filter returns to page 1.
* **Clock and calendar:** one self-contained HTML and JavaScript document shown with `st.iframe` (older Streamlit versions fall back to `st.components.v1.html`). The browser clock drives it and it needs no page refresh. Python only passes the 12 or 24 hour choice, the week start, the last scan time and the colour mode.
* **Live monitoring and auto refresh:** an `st.fragment` that reruns only the page body at the chosen interval. Monitoring pauses while you are on another page.
* **Website import:** all rules (addresses, download limits, column matching, label conversion) are plain Python in `frontend/webdata.py` and are unit tested. `frontend/views/web_import.py` only draws the form. The session keeps the downloaded bytes, the column names and a five row preview, and parses the full table once, for the chosen columns only, when you press **Use this dataset**.
* **No hidden state:** scans, evaluations, snapshots and the loaded dataset live in the browser session. Scans and evaluations are cleared when you retrain the model, because they would describe a different model.
* **No `pages/` folder.** Streamlit would turn it into automatic multipage navigation and show a second, unstyled menu.

![Folders and files](docs/images/diagrams/project-structure.svg)

<p align="right"><a href="#cyberguard-ai">Back to top</a></p>

## The failing test, explained

<details>
<summary>The v3.0 run on the owner's machine gave 206 passed and 1 failed (click to open)</summary>

`tests/test_integration.py::test_dataset_scan_then_threat_analysis` failed with `KeyError: 'st.session_state has no key "scan"'`.

* **Cause:** an application bug, not a test problem. The dashboard sent the dataset to `POST /predict/batch` in fixed chunks of 500 records. The test server allows at most 50 per request (`CYBERGUARD_MAX_BATCH_SIZE`), so the API answered HTTP 413. The dashboard showed "Scan failed" and never stored a scan, which is why the test later found no `scan` key. Any deployment that lowers the limit below 500 would have failed the same way.
* **Fix:** `GET /health` now reports `max_batch_size`, and the dashboard chooses its chunk size with `scan_chunk_size()`: 500, or less if the server accepts less. The test was not weakened or changed in what it checks. Its failure message now includes the dashboard's own errors, so a similar failure is easier to read.
* **Covered by:** a unit test for `scan_chunk_size`, a test that `/health` matches the enforced limit and that the API still answers 413 above it, and the original integration test.

</details>

## Verification status

![Verification matrix](docs/images/diagrams/verification.svg)

**Executed in the build environment (Linux, Python 3.13, no network for installs)**

* `python -m pytest`: **361 passed, 0 failed, 3 skipped**. The skipped files (`test_api.py`, `test_dashboard.py`, `test_integration.py`) need FastAPI or Streamlit, which were not installed there. So the real FastAPI tests, the real Streamlit AppTest tests (including the two new website import tests and the dark and light switch tests) and the integration test that failed for you in v3.0 were **not** run here.
* `mypy` on `backend`, `frontend` and `tests`: no issues, third-party stubs ignored.
* **Website import:** `tests/test_webdata.py` runs the real download code against a small HTTP server on the same computer: redirects, a redirect loop, gzip, a web page instead of a file, 403, 404, an empty file, the size limit, the private-address block (including a redirect to a private address) and the column matching. No real website was contacted.
* **A page-by-page run with stand-ins.** The dashboard code was executed page by page against throwaway stand-ins for Streamlit and Plotly (152 page runs, 147 completed and 5 stopped on purpose with a clear message, none failed: online and offline backend, both colour modes, navigation, chunked scans, filters, paging, manual prediction, evaluation, live monitoring, settings, uploads, a missing dataset, and the website import from a local server). The route functions were run against a stand-in for FastAPI. The stand-ins are not shipped and are **not** a substitute for the real libraries.
* **Rendered in a real browser.** Headless Chrome rendered pages built from the project's **real stylesheet and real HTML builders** in dark and light mode (the [screenshots](#screenshots)), and a script measured the v3.3 pages in both modes at seven widths from 360 to 1440 px (98 measurements): the page never scrolled sideways and no card label, value, title or pill was clipped. The one element wider than the window is the decorative ring graphic in the welcome banner, which is cut off on purpose. This covers only the HTML imitation, not Streamlit's own layout. The glowing borders, the Dark and Light switch and the layout were looked at in both modes.
* The clock and calendar JavaScript was run with Node.js against a small fake DOM.
* **The interactive guide** (`docs/guide.html`) was opened in headless Chrome: 53 behaviour checks (tabs, Dark and Light switch, all 8 screenshots in all 4 display modes, lightbox, the 8-step website import walkthrough, the severity tester against the real rule, search, the settings filter, copy buttons), no console errors, and no sideways scrolling at 1440, 820 and 390 px in both modes.
* A scan of all text files, SVG and HTML included, for em dashes and en dashes passes (part of the test suite), and a test checks that every image the README and the guide use exists.

**Not executed. Please run these on your machine**

* `python -m pytest` with the packages installed: the only way to run the real FastAPI and Streamlit tests. Please send me the output if anything fails.
* **The real Streamlit page.** The browser check used a plain HTML imitation of Streamlit's layout, so Streamlit's own widgets and the CSS selectors that restyle them were **not** seen rendered. This matters most for **light mode**: the overrides that repaint Streamlit's inputs, tabs, tables, pop-ups and file uploader for a light background could not be checked against the real widgets. Hover, focus and the orbiting light on KPI cards were not exercised either. Some selectors may need a small update on your Streamlit version.
* **Plotly charts.** Plotly was not installed, so no chart was drawn. The glowing lines, multi-colour bars, the donut light rings, the `theme=None` text fix and the light-mode colour swap are untested against the real library. The 24 tests in `tests/test_lighting.py` check the numbers and the structure (ring sizes, colours, fonts, bar heights), not the pixels. The charts in the screenshots are SVG imitations.
* **A real website.** The import was never run against a real website, so TLS certificates, CDNs that answer a script differently, and sites that block scripts are untested. Please try a raw GitHub CSV link and tell me what you see.
* `st.iframe` with the real Streamlit release, the dashboard on Windows, and the network collector on Windows (it was only run on Linux).
* **The Refresh button overlap.** The cause could not be seen in your cropped screenshot. The fix (control rows wrap) is a general one and was only checked in the browser imitation. If anything still overlaps, send a screenshot of the top of that page.

## Known limitations

* No authentication. The API binds to `127.0.0.1`. Do not expose it to a network: `/network/snapshot` reveals local connection and process information, and `/model/train` is unauthenticated.
* Live Network is a point-in-time snapshot. Short-lived connections between refreshes are missed.
* Live data cannot be scored (see above). The model only scores CSV or manually entered records.
* The shipped sample has no labels, so no accuracy can be reported for it. Add verified labels to measure it.
* With few labelled anomalies the evaluation is noisy. The page warns when the test split has fewer than 30.
* The rule-based severity thresholds are heuristics, not calibrated.
* Single-process, in-memory model. Retraining replaces the model of the running API only.
* Session data (scans, snapshots, the loaded dataset, display preferences including Dark or Light) is lost when the browser tab is refreshed.
* The traffic-over-time chart needs live readings. It is empty until the dashboard has taken at least two.
* Detection Center and Threat Analysis show no event times, because the dataset has none.
* The website import needs a direct link to a CSV file with a header row, takes the first 100,000 rows, and cannot log in to a website.
* Public intrusion datasets do not contain this project's five features exactly. The column choice is yours, and a poor match gives a meaningless result.

## Troubleshooting

| Symptom | Fix |
|---|---|
| Dashboard says the backend is offline | Start `uvicorn` first, check `CYBERGUARD_API_URL`, open http://127.0.0.1:8000/health |
| `/health` shows `degraded` | The dataset is missing or invalid. Read the `detail` field or the API terminal log. |
| `ModuleNotFoundError: backend` | Run commands from the `CyberGuard-AI` folder. |
| Process names show "Process info unavailable" | Permissions. Start the API from an Administrator terminal. Names are left empty rather than guessed. |
| Evaluation says accuracy cannot be established | The dataset has no label column, or fewer than 25 normal or 25 anomalous labels. |
| Clock panel is empty | The Streamlit version has neither `st.iframe` nor `st.components.v1.html`. Run `pip install -U streamlit`. |
| `TypeError` about `width` | Upgrade Streamlit: `pip install -U streamlit`. |
| Navigation rows look like plain buttons, or cards look unstyled | Hard refresh the page (Ctrl+F5). If it persists, your Streamlit version changed its HTML, and the selectors in `frontend/theme.py` (the `st-key-navitem_` and `st-key-navactive_` rules) need an update. |
| Light mode has a dark input, tab bar or pop-up somewhere | A Streamlit widget was not covered by the light overrides. Note which one and look at `_LIGHT_OVERRIDES` in `frontend/theme.py`. Dark mode is the fully designed base. |
| Chart text (axis labels, legend) looks pale in light mode | Make sure the charts are drawn with `st.plotly_chart(..., theme=None)` (see `show_chart` in `frontend/common.py`) and hard refresh with Ctrl+F5. |
| A donut glow looks off centre or too weak | The light rings are controlled by `DONUT_SCALE` and the strength factor in `frontend/theme.py`. Lower the opacities in `_glow_pies` for a softer look. |
| Buttons or controls overlap on a narrow window | Widen the window or zoom out. Rows wrap below 190 px per column (`stHorizontalBlock` rule in `frontend/theme.py`). |
| The Dark or Light choice resets | It is kept in the session and is lost when the browser tab is refreshed. |
| "That address points at this computer or a private network" | Intentional. For a trusted local server, set `CYBERGUARD_ALLOW_PRIVATE_URLS=1` before starting the dashboard. |
| "That address returns a web page, not a data file" | Open the file's Raw or Download link and paste that address. For GitHub, a `.../blob/...` link is converted for you. |
| "The website refused access (HTTP 403)" | The file needs a login or blocks scripts. Download it in your browser and use **Upload a file** instead. |
| "Some features could not be matched by name" | Expected for most public datasets. Choose the closest honest column for each feature, or leave the file alone if there is none. |
| Rows are rejected after a website import | Switch on **Round decimal numbers**, then read the validation report for the reasons. |
| The clock shows the wrong format | Change Clock format in Settings, Display preferences. |
| CSV upload is not in the sidebar | It is in Traffic Explorer, tab Data & Model Information. |

## Explaining the project

1. **Problem:** find unusual traffic without labelled attacks, so supervised learning is not possible by default.
2. **Method:** an Isolation Forest isolates points with random splits. Anomalies need fewer splits, so they get lower scores.
3. **Evaluation:** without labels the project only checks stability and says that accuracy cannot be established. With labels it tunes on a validation split and reports once on a held-out test split, with the majority-class baseline next to accuracy.
4. **Design:** the model sits behind a validated REST API, the dashboard talks to it over HTTP, and model output and rule severity are kept apart on purpose.
5. **Honesty:** the 10 % flagged on training data is a consequence of `contamination`. Live socket data cannot provide bytes per connection or failures, so it is shown but not scored. The README says which screenshots are previews.
6. **Engineering:** one palette drives two themes with a tested contrast floor, the website import is pure Python with its safety rules under test, and what could not be tested is written down instead of implied.
7. **Next step:** a labelled dataset with an honest equivalent for every feature, a byte-level data source, and real screenshots from a running app.

## Project structure

```
CyberGuard-AI/
    .streamlit/config.toml     dashboard base theme
    backend/                   config, dataset, features, rules, schemas, model, evaluation, service, network_collector, main
    frontend/                  dashboard, common, api_client, webdata, theme, palette, icons, ui, widgets, explorer, analysis, reporting
        views/                 overview, live, traffic, web_import, detection, evaluation_view, threats, reports, settings_view
    data/network_traffic.csv   synthetic sample, replace with your data
    docs/
        guide.html             the interactive guide (open it in a browser)
        images/hero.png        dark and light side by side
        images/screens/        16 screenshots, 8 pages in dark and light
        images/diagrams/       SVG diagrams
    scripts/                   generate_sample_data.py, run_api.bat, run_dashboard.bat, run_tests.bat
    tests/                     the pytest suite
    pytest.ini  requirements.txt  requirements-dev.txt  README.md
```

<p align="right"><a href="#cyberguard-ai">Back to top</a></p>
