# Titans Media — Campaign Observatory

**Read-only campaign analytics dashboard**

Campaign Observatory is a local web application for monitoring advertising performance. It brings campaign metrics, daily trends, period comparisons and rule-based insights into a single dashboard.

The application can be evaluated without a Meta account or access to confidential company data.

## Contents

- [1. Quick start](#1-quick-start)
- [2. Choose a data source](#2-choose-a-data-source)
- [3. Enable private data access](#3-enable-private-data-access)
- [4. Import Excel or CSV data](#4-import-excel-or-csv-data)
- [5. Connect a Meta advertising account](#5-connect-a-meta-advertising-account)
- [6. Work with the dashboard](#6-work-with-the-dashboard)
- [7. Data validation and security](#7-data-validation-and-security)
- [8. Project structure and technology](#8-project-structure-and-technology)
- [9. Testing and verification](#9-testing-and-verification)
- [10. Troubleshooting](#10-troubleshooting)

## 1. Quick start

### Requirements

- Python 3 (Python 3.11 or newer recommended; automated tests ran on Python 3.12).
- A modern web browser.
- Internet access for the initial installation of Python dependencies and for live Meta requests.

No database, Node.js runtime or Meta token is required to run the demo. Node.js is only needed to run the JavaScript developer tests.

### Windows — recommended

1. Download and extract the project ZIP, or clone/download the GitHub repository.
2. Open the extracted project folder. It should contain `app.py` and `start_windows.bat`.
3. Double-click `start_windows.bat`. The script creates a local virtual environment, installs the dependencies and starts the server.
4. Keep the command window open.
5. Open **http://127.0.0.1:8000** in your browser.
6. Sign in with the public demo credentials:

   | Field | Value |
   | --- | --- |
   | Username | `demo` |
   | Password | `demo-dashboard` |

The demo is ready to use. No `.env` file is needed for this first evaluation.

To stop the server, press **Ctrl+C** in the terminal or close its window.


## 2. Choose a data source

| Data source | Description | Setup required |
| --- | --- | --- |
| **Demo data** | Synthetic advertising portfolios, campaigns and daily metrics. | None |
| **Excel / CSV Import** | Daily campaign data from a local spreadsheet or CSV. | Custom local sign-in and a compatible file |
| **Live Meta** | Read-only reporting from authorized Meta advertising accounts. | Custom local sign-in and an authorized access token |

Select the source from **Overview → Data source**. Once private access is configured, switching sources does not require editing configuration files or restarting the application.

Demo data never substitutes for missing or failed live or imported data. Each source is identified in the dashboard.

## 3. Enable private data access

The default demo login intentionally cannot import private files or add real Meta credentials.

1. Stop the application.
2. Copy the file `.env.example` and rename the copy to `.env`. Keep both files in the project root, next to `app.py`.
3. Open `.env` in a text editor. Set your own username and a unique password of at least **12 characters**. Do not use the public demo password.
4. For interactive evaluation, leave `DATA_MODE=demo` and leave the Meta token fields empty.

Example configuration (replace the username and password with your own values):

```dotenv
DATA_MODE=demo
APP_USERNAME=your_username
APP_PASSWORD=replace_with_your_unique_password
PORT=8000
COOKIE_SECURE=false

META_ACCESS_TOKEN=
META_API_VERSION=
META_CONVERSION_ACTION=purchase
META_DEBUG_ACCESS_TOKEN=
```

5. Save the file. On Windows, make sure it is named exactly `.env`, not `.env.txt`.
6. Restart the application using the quick-start instructions.
7. Sign in with your new local credentials.

You can now use Demo data, Excel / CSV Import and authorized Meta connections. These are application credentials, not your Facebook login. The `.env.example` file is only a template; the application actually reads `.env` (or environment variables set externally).

> Never commit or distribute your private `.env` file. The example contains no real access token. Leave `COOKIE_SECURE=false` for the default local HTTP server; public or HTTPS deployment requires additional configuration and security work.

## 4. Import Excel or CSV data

Use this option to evaluate the complete analytics workflow without a Meta token.

### 4.1 Prepare a compatible file

The first row must contain column headers. Every following row should represent **one campaign on one calendar day**, for a single advertising account and currency.

Example:

| Date | Campaign | Spend | Impressions | Clicks | Purchases | Status | Currency |
| --- | --- | ---: | ---: | ---: | ---: | --- | --- |
| 2026-11-25 | Winter collection | 65.45 | 4081 | 95 | 6 | ACTIVE | EUR |
| 2026-11-26 | Winter collection | 79.90 | 4982 | 123 | 8 | ACTIVE | EUR |

Accepted formats:

- Excel `.xlsx` or UTF-8 `.csv` (comma, semicolon or tab separated).
- Up to 5 MB, 5,000 data rows per sheet, 80 columns and 20 worksheets. XLSX expanded-size limit: 32 MB.
- Excel date cells, ISO dates (`YYYY-MM-DD`) or `DD.MM.YYYY`.
- Numeric Excel cells or numeric text with a consistent decimal separator and no thousands separator.
- Values only: replace Excel formulas with their calculated values before importing. Legacy `.xls`, macro-enabled workbooks and formula/error cells are not supported.

The built-in **Download CSV template** button provides a small example. For a larger test, use the separately supplied `Titans_V5_Test_Import.xlsx` (if included with the submission).

### 4.2 Upload and map columns

1. Sign in with the custom credentials from section 3.
2. In **Overview**, select **Excel / CSV Import** from **Data source**.
3. Choose the file and click **Preview file**.
4. For an Excel workbook with multiple sheets, select the worksheet containing the daily data.
5. Review the first five rows and confirm the suggested column mappings. The application recognizes common column names, including several Slovak aliases.

| Dashboard field | Example spreadsheet header | Required? |
| --- | --- | --- |
| Campaign name | Campaign / Názov kampane | Yes |
| Daily date | Date / Dátum | Yes |
| Spend | Spend / Náklady | At least one of the four metrics |
| Impressions | Impressions / Zobrazenia | |
| Clicks | Clicks / Kliknutia | |
| Conversions | Purchases / Nákupy | |
| Campaign status | Status | Optional |
| Account | Account | Map if detected |
| Currency | Currency / Mena | Map if detected |
| End date | Date end | Map if detected; must equal daily date |
| Campaign ID | Campaign ID | Map if detected |

If the company uses different header names, select the corresponding source columns manually. Unrelated extra columns can be left unmapped. Verify meanings as well as names; for example, video views are not automatically equivalent to ad impressions.

6. Complete the import settings:
   - **Imported account name:** a display name for the imported account.
   - **Currency (ISO code):** e.g. `EUR`.
   - **Conversion action:** describes the mapped conversion metric (e.g. `purchase`).
   - **Text decimal format:** Dot (`123.45`) or Comma (`123,45`).
7. Confirm that the file contains daily campaign-level data for one account and currency, not period totals.
8. Click **Validate & import**.

The dashboard loads the imported dataset. Its initial date range covers the available dates, capped at the most recent 91 days. Use the usual filters to explore the file.

### 4.3 Test the supplied sample

The test workbook contains synthetic data for four campaigns over 28 days (112 observations), from **25 November to 22 December 2026**.

Choose all campaigns and the complete date range. Expected totals:

| KPI | Expected result |
| --- | ---: |
| Total spend | €6,681.99 |
| Impressions | 506,100 |
| Clicks | 12,640 |
| CTR | 2.50% |
| CPC | €0.53 |
| Conversions | 845 |
| CPA | €7.91 |

Retargeting should have the most conversions (436) and the lowest observed CPA (€3.18). Insights should identify unusual daily spend on 19 December 2026.

To test a previous-period comparison:

1. Set **From** to 9 December 2026 and **To** to 22 December 2026.
2. Enable **Compare previous period**.
3. Click **Apply filters**.

The application compares the selected 14 days with 25 November – 8 December 2026 using the same imported file. No second upload is necessary.

### 4.4 Replace or remove imported data

Use the import panel to preview another file and validate it. A successful import replaces the previous dataset; files are not automatically merged. If validation fails, the previous valid dataset remains available.

Use **Remove imported data** to clear the active dataset. Imported data is also cleared on sign-out, session expiration or server restart.

## 5. Connect a Meta advertising account

This workflow requires an account with permission to access the relevant Meta advertising assets. No company credentials are supplied with the project.

### 5.1 Obtain an authorized access token

1. Sign in to [Meta for Developers — Graph API Explorer](https://developers.facebook.com/tools/explorer/).
2. Select your authorized Meta application and a supported Graph API version.
3. Generate a user access token with `ads_read` and `business_management` permissions, as required by this prototype.
4. Ensure that the user and application are authorized to access the desired ad accounts/business assets. A valid token alone does not grant access to all accounts.

Meta application configuration, review requirements and token availability depend on the organization's own setup. Use only a token you are authorized to use.

### 5.2 Add the connection to Campaign Observatory

1. Sign in with your custom local credentials (section 3).
2. Open **Connections** in the sidebar and click **Add connection**.
3. Enter:
   - **Connection name:** a recognizable name for the account.
   - **Access token:** paste your own authorized token.
   - **API version:** use the supported version selected in Meta's explorer (do not assume the default version is appropriate for every account).
   - **Conversion action:** for example, `purchase` if purchases are the metric to report.
4. Click **Test connection**. Check the returned identity, permissions and available ad-account information.
5. If successful, click **Save & connect**.
6. Return to **Overview** and select **Live Meta**, the saved connection, business portfolio and ad account.
7. Set the desired dates and click **Apply filters** or **Refresh data**.

Where available, you can select directly accessible ad accounts even if no business portfolio is returned.

### 5.3 Manage connections

- **Check status** refreshes available connection details.
- **Replace token** lets you update an expired token without restarting the server.
- **Remove** removes the connection from this session; it does not revoke the token in Meta.
- Expiration is displayed when Meta provides the information; otherwise it is shown as unknown.

Connections entered through the interface are session-only. They must be added again after sign-out, expiration or restart. The optional environment-configured token is a separate startup mechanism; it is not required for the recommended UI workflow.

## 6. Work with the dashboard

### Overview and filters

Select the business portfolio, advertising account, campaign (or all campaigns), and date range. Click **Apply filters**. Each requested reporting period may cover up to 91 calendar days and must not extend into the future.

### Key metrics

| Metric | Meaning / calculation |
| --- | --- |
| Total spend | Total advertising cost in the account currency |
| Impressions | Total recorded ad displays |
| Clicks | Total recorded ad clicks (not necessarily link clicks) |
| CTR | Clicks / Impressions × 100% |
| CPC | Spend / Clicks |
| Conversions | Count of the selected conversion action |
| CPA | Spend / Conversions |

Ratios are calculated from aggregated totals rather than averages of individual campaign ratios. Missing data or a zero denominator produces an unavailable value (—), not a fabricated zero.

### Compare previous period

The previous period immediately precedes the selected dates and has the same number of calendar days. Percentage changes are relative to the preceding period; a zero or missing baseline cannot produce a meaningful percentage change.

Green indicates a favorable direction for the metric, red an unfavorable direction, and neutral coloring is used for spend, unchanged or unavailable changes. A lower CPC or CPA is generally favorable; a change in spend alone does not determine success.

Excel/CSV comparisons use dates within the same imported dataset. Select two periods with adequate coverage: absent dates are not generated, and partial periods can otherwise yield misleading comparisons.

### Performance, Campaigns and Insights

- **Performance:** daily trend chart with a selectable metric and daily value inspection, plus a campaign spending comparison.
- **Campaigns:** campaign breakdown with metrics, names and available status. PAUSED indicates a paused campaign, not necessarily poor performance; historical results remain visible.
- **Insights:** deterministic observations, including the most conversions, lowest observed CPA, spend with zero recorded conversions, and daily spend more than two population standard deviations from the selected-period mean (at least seven available daily values). They are descriptive signals, not AI predictions or recommendations to change budgets.

### Export and appearance

Use **Export CSV** to download the current campaign-level report, including source, account, currency, dates and metrics. The export is aggregated over the selected period, not a daily source file, and cannot be reimported directly as a multi-day report.

Use the light/dark mode button to switch the interface appearance.

## 7. Data validation and security

### Handling unexpected data

- Meta API fields are requested explicitly. Reordered or extra fields do not affect recognized metrics; unknown fields are ignored.
- File imports use column mapping rather than fixed column positions.
- Invalid dates, duplicate campaign/day rows, duplicate headers, inconsistent detected or mapped accounts/currencies, and multi-day totals are rejected.
- Invalid or missing numeric metrics remain unavailable. A missing component makes its affected total/ratio unavailable, while valid zero values are retained.
- The dashboard shows data-quality warnings when applicable. It distinguishes missing observations from zero recorded activity.
- A critical live report error is reported to the user rather than replaced with synthetic data. A previous-period error does not invalidate an otherwise available current report.

### Security and scope

The application is a **local, read-only assessment prototype**, not a production multi-tenant service.

- The supplied startup script binds the server to `127.0.0.1`.
- Custom-password checks protect private imports and real token entry. Sign-in sessions expire after eight hours.
- UI-entered tokens and imported datasets are held in server memory for the sign-in session. Tokens are masked in the form and not returned by the reporting API or persisted in browser storage.
- Imported spreadsheet contents are not sent to Meta.
- No real company secrets, credentials or advertising exports are included in the repository. Do not share private `.env` files, tokens or confidential client data.
- The app does not create, edit, activate or pause campaigns. Production deployment would require HTTPS, stronger identity/access management, hardened file handling and secure credential storage; OAuth login and persistent multi-user storage are outside the current scope.

## 8. Project structure and technology

```text
titans-dashboard-v5/
├── app.py                 # FastAPI routes, sessions, report aggregation
├── connections.py         # session connection records
├── data.py                # demo and Meta providers
├── file_provider.py       # Excel/CSV parsing and mapping
├── validation.py          # response and metric validation
├── static/                # HTML, CSS and JavaScript frontend
├── tests/                 # Python and JavaScript regression tests
├── requirements.txt      # Python dependencies
├── start_windows.bat      # Windows launcher
├── .env.example           # configuration template
├── .gitignore             # local/private file exclusions
└── README.md
```

**Technology:** Python, FastAPI, Uvicorn, httpx (test client dependency), openpyxl, HTML, CSS and vanilla JavaScript. No external frontend CDN or database is required.

All three providers deliver normalized campaign observations into shared reporting and validation logic. This keeps KPI definitions and dashboard behavior consistent while preserving source separation.

## 9. Testing and verification

### Automated tests

Version 5 passed **60 Python tests**, including 18 dedicated to file import. The existing JavaScript KPI and validation UI tests and syntax checks also passed.

With the project environment selected, run:

```bash
python -m unittest discover -s tests -v
node --check static/app.js
node tests/test_kpi_comparison.cjs
node tests/test_validation_ui.cjs
```

Use the virtual environment's Python executable instead of `python` if it is not activated. Node.js is required only for the JavaScript commands.

### Manual verification

| Scenario | Verification status |
| --- | --- |
| Demo dashboard, filters, performance, CSV export and theme switching | Verified in earlier versions |
| Invalid Meta token rejection | Verified in earlier versions |
| Authorized Meta token, account access and successful empty report | Verified in V4.1 |
| Import of the 112-row sample Excel file, automatic column mapping | Verified in V5 browser |
| All seven sample KPI totals, daily trend, campaign breakdown and Insights | Verified in V5 browser |
| Non-empty live Meta campaign performance | Not verified with a real company's campaign data |
| Full V5 browser regression suite | Not performed; automated and selected manual testing only |

Mocked Meta responses support backend regression testing but are not evidence of live access to a company's accounts.

## 10. Troubleshooting

| Problem | What to check |
| --- | --- |
| The launcher closes or cannot install packages | Check Python installation and network access. Try the manual installation commands. |
| Browser cannot open the dashboard | Keep the server running; check the terminal for errors and use the configured port. |
| Port 8000 is already in use | Stop the other local server or set a different `PORT` in your local `.env` and restart. |
| Custom login is not recognized | Check the exact `.env` filename/location, username and password, external environment variables, and restart. |
| Excel import or Meta connection is disabled | Use a unique custom password of at least 12 characters, not the public demo login. |
| Excel import is rejected | Check headers, daily grain, worksheet, duplicate rows, dates, numeric format, account/currency and formula cells. |
| Meta token is invalid or expired | Generate a fresh authorized token and use **Replace token**. Check permissions, API version and account access. |
| Live report has no values | Check selected account, campaign, dates and availability of recorded advertising data. An empty successful report is not necessarily a connection error. |
| Previous-period values are unavailable | Check that the selected source contains observations for the preceding interval. For Excel imports, use one file covering both periods. |
| An imported dataset or connection disappears after sign-out | Expected session-only behavior; import the file or connect again. |

For a first evaluation, start with the demo, configure private access, and run the sample Excel import. Live Meta is optional and requires authorized access to real advertising assets.
