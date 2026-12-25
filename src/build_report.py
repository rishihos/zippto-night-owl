"""Build the report HTML, the standalone memo HTML and both PDFs.

Prereqs: pipeline.py, analysis.py, build_charts.py have run, and a local HTTP
server is serving the repository root at http://127.0.0.1:8765 (for Playwright
to load relative figures and take the dashboard screenshot).

Usage:
    python src/build_report.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd
from playwright.sync_api import sync_playwright
from pypdf import PdfReader

sys.path.insert(0, str(Path(__file__).resolve().parent))
from analysis import inr  # noqa: E402


ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "outputs"
REPORT = ROOT / "report"
SHOTS = ROOT / "screenshots"
PUBLIC = "https://rishihos.github.io/zippto-night-owl"
REPO = "https://github.com/rishihos/zippto-night-owl"
EXE = Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe")


def esc(x) -> str:
    return (
        str(x).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    )


def money(x, d=2) -> str:
    return inr(x, d)


def smoney(x, d=2) -> str:
    return ("+" + inr(x, d)) if x > 0 else inr(x, d)


def signed(x, d=4) -> str:
    if x > 0:
        return "+" + f"{x:.{d}f}"
    return f"{x:.{d}f}".replace("-", "−")


def pp_signed(x, d=2) -> str:
    return (f"+{x:.{d}f} pp" if x > 0 else f"{x:.{d}f} pp").replace("-", "−")


def pdisp(p) -> str:
    if p is None or pd.isna(p):
        return "—"
    return "&lt;0.001" if p < 0.001 else f"{p:.3f}"


def eff_label(metric: str) -> str:
    return {
        "conversion": "Night conversion · any night order",
        "orders_per_assigned_user": "Night orders / assigned user",
        "aov_gmv": "AOV · gross GMV / night order",
        "net_aov": "Net AOV · after refunds",
        "variable_cm_per_order": "Variable CM / night order",
        "variable_cm_per_assigned_user": "Variable CM / assigned user",
        "contribution_margin_per_order": "Fully-loaded CM / night order",
        "contribution_margin_per_assigned_user": "Fully-loaded CM / assigned user",
    }[metric]


def effect_value(e, val) -> str:
    if e.unit == "%":
        return f"{val:.2f}%"
    if e.unit == "orders":
        return f"{val:.4f}"
    return money(val, 2)


def effect_diff(e) -> str:
    if e.unit == "%":
        return pp_signed(e.difference, 2)
    if e.unit == "orders":
        return signed(e.difference, 4)
    return smoney(e.difference, 2)


def effect_ci(e) -> str:
    if e.unit == "%":
        return f"[{signed(e.ci_low, 2)}, {signed(e.ci_high, 2)}] pp".replace("-", "−")
    if e.unit == "orders":
        return f"[{signed(e.ci_low, 4)}, {signed(e.ci_high, 4)}]"
    return f"[{smoney(e.ci_low)}, {smoney(e.ci_high)}]"


def row(cells, cls="", numeric_from=None) -> str:
    parts = []
    for i, c in enumerate(cells):
        klass = "num" if numeric_from is not None and i >= numeric_from else ""
        parts.append(f'<td class="{klass}">{c}</td>')
    return f'<tr class="{cls}">' + "".join(parts) + "</tr>"


def table(headers, rows, cls="", numeric_cols=None) -> str:
    numeric_cols = numeric_cols or set()
    head = "".join(
        f'<th class="{"num" if i in numeric_cols else ""}">{h}</th>'
        for i, h in enumerate(headers)
    )
    body = []
    for r in rows:
        if isinstance(r, tuple) and len(r) == 2 and isinstance(r[0], str) and isinstance(r[1], list):
            rcls, cells = r
        else:
            rcls, cells = "", r
        parts = []
        for i, c in enumerate(cells):
            parts.append(f'<td class="{"num" if i in numeric_cols else ""}">{c}</td>')
        body.append(f'<tr class="{rcls}">' + "".join(parts) + "</tr>")
    return f'<div class="table-wrap"><table class="{cls}"><thead><tr>{head}</tr></thead><tbody>' + "".join(body) + "</tbody></table></div>"


def new_page(content: str) -> str:
    return f'<section class="new-page">{content}</section>'


def memo_body() -> str:
    return """
    <div class="memo-head">
      <div>
        <p class="eyebrow">Zippto Night Owl · CFO memo · 23 December 2026</p>
        <h2>Stop scaling night free delivery</h2>
      </div>
      <div class="tofrom">To: Chief Financial Officer<br>From: Data &amp; Analytics<br>Re: Post-launch readout and decision</div>
    </div>
    <div class="memo-decision">
      <span class="label">Decision requested</span>
      <h3>Do not roll out blanket night free delivery. Hold standard night pricing and authorise only a capped, targeted test with a contribution guardrail.</h3>
      <p>Night delivery is already loss-making after its store-night fixed cost. The offer bought frequency, not conversion or basket, and the frequency gain disappeared by week 16. Repeating it at scale would pay ₹25 per order to accelerate a negative-margin pool.</p>
    </div>
    <div class="memo-evidence">
      <div class="memo-ev">
        <span class="nummark">01</span>
        <span class="stat neg">−₹24.36 / order</span>
        <h4>Night is loss-making at full cost</h4>
        <p>29,343 night orders since launch generated <b>−₹7.15 lakh</b> contribution after <b>₹20.61 lakh</b> of store-night fixed cost. All four cities lose; Hyderabad is worst at −₹54.67/order. Variable contribution is +₹45.87 before fixed cost: today's mix needs ~44,900 night orders (+53%) to break even.</p>
      </div>
      <div class="memo-ev">
        <span class="nummark">02</span>
        <span class="stat">+14.9% orders · −₹12.73 / user</span>
        <h4>The offer buys the wrong thing</h4>
        <p>Across 42,000 assigned customers, free delivery raised night orders per user from 0.650 to 0.747 (+0.0966; 95% CI 0.0675–0.1250; p&lt;0.001). Conversion (+0.35 pp; p=0.37) and AOV (+₹0.99; p=0.71) did not move. Variable contribution per assigned user fell from ₹38.44 to ₹25.71 (−₹12.73; 95% CI −14.39 to −11.17), about <b>−₹2.69 lakh</b> over eight weeks on the treated arm.</p>
      </div>
      <div class="memo-ev">
        <span class="nummark">03</span>
        <span class="stat">0.0000 · week-16 gap</span>
        <h4>The lift is novelty, not a run-rate</h4>
        <p>The frequency gap fell from <b>+0.0290</b> orders/user in W9 to <b>0.0000</b> in W16; the W9–10 average (+0.0252) is <b>70% larger</b> than W11–16 (+0.0077). The interaction is −0.00337 orders/user/week (p&lt;0.001). The weekly buyer gap fell from +1.96 pp to −0.24 pp; AOV had no trend (p=0.49). Randomisation was balanced, adjusted estimates were unchanged, and day outcomes were a clean placebo.</p>
      </div>
    </div>
    <div class="memo-risks">
      <div>
        <h4>Risks and limits</h4>
        <ul>
          <li>Eight-week experiment in one extract; there was no pre-launch night baseline, so no night difference-in-differences. The fade is consistent with novelty/fatigue, not the only possible cause.</li>
          <li>The ₹20.61 lakh fixed cost assumes 16 stores open for 56 nights at ₹2,300; actual avoidable cost depends on leases and operating choices. Overheads, payment fees and marketing are excluded.</li>
          <li>A 3-day tenure imbalance (SMD −0.026) is immaterial after adjustment. Conversion and AOV confidence intervals include zero.</li>
        </ul>
      </div>
      <div>
        <h4>What would change the decision</h4>
        <ul>
          <li><b>Partner funding or a capped basket rule:</b> a partner covering the ₹25 fee, or a minimum basket that lifts AOV by about ₹112/order at the 22% goods margin, would offset the fee give-up. Test it without the blanket waiver.</li>
          <li><b>Re-test after novelty washes out:</b> pre-register incremental variable contribution per assigned user as the primary metric and enlarge only if its 95% lower bound is above zero over more than eight weeks.</li>
          <li><b>Density or cost redesign:</b> pause low-volume store-nights if contracts allow, or lower the ₹58 rider cost through routing. These attack the real gap — fixed cost per order.</li>
        </ul>
      </div>
    </div>
    <div class="memo-footer">
      <b>Evidence base:</b> 340,249 raw rows → 316,981 cleaned delivered orders; 10,005 refunds linked to originals; 42,000 customers randomised 50/50; 5,000-replicate customer bootstrap; cluster-robust adjusted checks. Dollar amounts in INR; “CM” means contribution margin.
      &nbsp; <a href="https://rishihos.github.io/zippto-night-owl/dashboard/">Live dashboard</a> · <a href="https://rishihos.github.io/zippto-night-owl/report/Zippto_Night_Owl_Report.pdf">Full report</a> · <a href="https://github.com/rishihos/zippto-night-owl">GitHub</a>
    </div>
    """


def build_html() -> str:
    ar = json.loads((OUT / "analysis_results.json").read_text(encoding="utf-8"))
    ps = ar["pipeline_summary"]
    band = pd.read_csv(OUT / "unit_economics_by_band.csv").set_index("band")
    cb = pd.read_csv(OUT / "unit_economics_by_city_band.csv")
    quality = pd.read_csv(OUT / "data_quality.csv")
    citymap = pd.read_csv(OUT / "city_mapping.csv")
    eff = pd.read_csv(OUT / "experiment_effects.csv").set_index("metric")
    summ = pd.read_csv(OUT / "experiment_summary.csv").set_index("experiment_group")
    weekly = pd.read_csv(OUT / "experiment_weekly.csv")
    novelty = pd.read_csv(OUT / "novelty_tests.csv")
    adjusted = pd.read_csv(OUT / "experiment_adjusted.csv")
    placebo = pd.read_csv(OUT / "experiment_placebo.csv").set_index("metric")
    balance = pd.read_csv(OUT / "experiment_balance.csv")
    answers = ar["answers"]
    ue = ar["unit_economics"]["diagnostics"]
    decay = ar["experiment"]["novelty_decay"]

    night = band.loc["night"]
    day = band.loc["day"]
    effect = lambda m: eff.loc[m]
    n = lambda m: novelty.loc[novelty.outcome.eq(m)].iloc[0]
    adj = lambda m: adjusted.loc[adjusted.outcome.eq(m)].iloc[0]
    bal = lambda c: balance.loc[balance.covariate.eq(c)].iloc[0]

    # ------------------------------------------------------------- cover
    cover = f"""
    <section class="cover">
      <p class="eyebrow">Zippto Night Owl · Decision report · 23 December 2026</p>
      <h1>The midnight window is a <em>margin problem.</em></h1>
      <p class="lead">Night delivery is fast, habitual and losing money. A 42,000-customer experiment shows that buying more night frequency with free delivery makes the loss larger — and the lift fades to zero within eight weeks.</p>
      <div class="decision-box">
        <span class="label">The decision</span>
        <h2>Do not scale blanket night free delivery.</h2>
        <p>Frequency rises 14.9%, but conversion and AOV do not move; variable contribution falls <b>₹12.73 per assigned user</b>. Protect contribution and test only a capped, targeted offer with a pre-registered margin guardrail.</p>
      </div>
      <div class="cover-meta"><span><b>Period</b> 3 Aug–22 Nov 2026 · 16 weeks</span><span><b>Cleaned delivered orders</b> 316,981</span><span><b>Experiment</b> 42,000 customers · weeks 9–16</span><span><b>Currency</b> INR</span></div>
    </section>
    <div class="metric-strip">
      <div class="metric"><span>Delivered orders</span><strong>3,16,981</strong></div>
      <div class="metric"><span>Net GMV · since launch</span><strong>₹9.51 Cr</strong></div>
      <div class="metric"><span>Night order share</span><strong>16.89%</strong></div>
      <div class="metric bad"><span>Night CM / order</span><strong>−₹24.36</strong></div>
      <div class="metric good"><span>Experiment frequency lift</span><strong>+14.85%</strong></div>
      <div class="metric bad"><span>Variable CM / assigned user</span><strong>−₹12.73</strong></div>
    </div>
    <div class="cover-links"><span><b>Live dashboard:</b> <a href="{PUBLIC}/dashboard/">rishihos.github.io/zippto-night-owl/dashboard/</a></span><span><b>Report:</b> <a href="{PUBLIC}/report/Zippto_Night_Owl_Report.pdf">PDF</a></span><span><b>Repo:</b> <a href="{REPO}">github.com/rishihos/zippto-night-owl</a></span></div>
    <div class="toc">
      <a href="#summary"><span><b>01</b> Executive summary</span><span>1 page</span></a>
      <a href="#m1"><span><b>M1</b> Data quality &amp; the cleaning trail</span><span>pages 3–5</span></a>
      <a href="#m2"><span><b>M2</b> Unit economics by band and city</span><span>pages 6–7</span></a>
      <a href="#m4"><span><b>M4</b> Free-delivery experiment &amp; novelty</span><span>pages 8–10</span></a>
      <a href="#m3"><span><b>M3</b> The 12 answers</span><span>page 11</span></a>
      <a href="#m5"><span><b>M5</b> Live dashboard &amp; drill-down</span><span>page 12</span></a>
      <a href="#m6"><span><b>M6</b> One-page CFO memo</span><span>page 13</span></a>
      <a href="#m7"><span><b>M7</b> AI judgement &amp; limitations</span><span>page 14</span></a>
      <a href="#appendix"><span><b>A</b> Executable SQL for all 12 answers</span><span>pages 15+</span></a>
    </div>
    """

    # ---------------------------------------------------------- summary
    summary = f"""
    <div class="section-head" id="summary"><span class="mark">01</span><p class="eyebrow">The answer in one page</p><h2>Executive summary</h2><p class="dek">The night business has a demand story and a cost story. Only one of them is good.</p></div>
    <p class="pull">Night orders contribute +₹45.87 before fixed store cost — and −₹24.36 after it. Free delivery makes that gap worse by paying customers to order more.</p>
    <div class="three">
      <div class="box"><h4>What is working</h4><span class="big">80.3%</span><p class="small">Night on-time rate, 13.7 pp above day. Night customers are highly engaged: 85.7% of the 8,968 night buyers placed at least two night orders since launch. Night is 16.9% of orders and ₹13.94 Cr of gross GMV.</p></div>
      <div class="box coral"><h4>What is not</h4><span class="big neg">−₹24.36</span><p class="small">Fully-loaded contribution per night order, versus +₹94.88 by day. All four cities are negative after fixed cost; Hyderabad is worst at −₹54.67. Total night contribution is −₹7.15 lakh against ₹20.61 lakh of store-night fixed cost.</p></div>
      <div class="box navy"><h4>What the offer did</h4><span class="big">+14.9%</span><p class="small">More night orders per assigned user, with no significant change in conversion or AOV. Variable contribution fell ₹12.73 per assigned user and ₹24.70 per order. The weekly frequency gap faded from +0.0290 to ~0 by week 16.</p></div>
    </div>
    <h3>Three pieces of evidence for the decision</h3>
    <ol class="plain-list">
      <li><b>Night does not cover its fixed footprint.</b> The supplied cost sheet puts ₹2,300 per night-enabled store-night on 16 stores for 56 nights: ₹20.61 lakh. Spread over 29,343 night orders that is ₹70.23/order, against ₹45.87 of variable contribution. At the current mix, ~44,929 night orders would be needed to break even — 53% more than delivered since launch.</li>
      <li><b>The offer buys frequency, not profitable demand.</b> Intention-to-treat effects: +0.0966 night orders/user (95% CI 0.0675–0.1250; p&lt;0.001), +0.35 pp conversion (CI −0.41 to +1.11; p=0.366), +₹0.99 AOV (CI −4.10 to +6.26; p=0.710). Variable CM/order falls −₹24.70 (CI −25.85 to −23.54) and variable CM/user falls −₹12.73 (CI −14.39 to −11.17), about −₹2.69 lakh on the treated arm over eight weeks.</li>
      <li><b>The gain is front-loaded.</b> W9–10 average frequency gap +0.0252 orders/user versus +0.0077 in W11–16, a 70% fade. W16 conversion gap is −0.24 pp versus +1.96 pp in W9; AOV shows no trend (p=0.494). Randomisation was balanced, adjusted estimates are unchanged and day outcomes were a clean placebo.</li>
    </ol>
    <div class="callout"><span class="label">Recommendation</span><p><b>Stop the blanket waiver.</b> Keep the night service, but do not subsidise every night order. Authorise a capped, partner-funded or minimum-basket test only if it is measured on <b>incremental variable contribution per assigned user</b> after the novelty period, with a 95% lower bound above zero.</p></div>
    <div class="two">
      <div><h4>How to read the numbers</h4><p class="small">“CM” means fully-loaded contribution: net revenue after discounts and refund reversals, minus rider, packaging and allocated store fixed cost. “Variable CM” excludes the store fixed cost because it does not change when one more order is placed. The experiment is ITT: all 42,000 assigned customers stay in the denominator for all eight weeks.</p></div>
      <div><h4>What would change the answer</h4><p class="small">A partner funding the ₹25 fee, a basket rule that adds about ₹112/order of AOV at the 22% goods margin, or a cheaper/avoidable store-night footprint. Each attacks the real economics; none is delivered by a blanket fee waiver on this evidence.</p></div>
    </div>
    """

    # ------------------------------------------------------------- M1
    qrows = []
    for r in quality.itertuples(index=False):
        qrows.append((
            f'<td class="label">{esc(r.issue)}</td>'
            f'<td class="num">{int(r.rows_affected):,}</td>'
            f'<td><b>{int(r.before_count):,} → {int(r.after_count):,}</b><span class="sub">{esc(r.unit)}</span></td>'
            f'<td>{esc(r.fix)}</td>'
            f'<td>{esc(r.validation)}</td>'
        ))
    quality_html = (
        '<div class="table-wrap"><table class="tiny-table">'
        '<thead><tr><th>Issue</th><th class="num">Rows affected</th><th>Before → after</th><th>The fix</th><th>Validation</th></tr></thead>'
        '<tbody>' + "".join("<tr>" + x + "</tr>" for x in qrows) + "</tbody></table></div>"
    )
    city_rows = []
    for city in ["Bengaluru", "Mumbai", "Gurugram", "Hyderabad"]:
        raw_n = int(citymap.loc[citymap.city_clean.eq(city), "raw_rows"].sum())
        city_rows.append([f"<b>{city}</b>", f"{raw_n:,}", f"{ps['city_order_counts'][city]:,}"])
    city_html = table(
        ["Canonical city", "Raw rows (all spellings)", "Cleaned delivered orders"],
        city_rows, cls="small-table", numeric_cols={1, 2},
    )

    m1 = f"""
    <div class="section-head" id="m1"><span class="mark">M1</span><p class="eyebrow">Mandatory · Data quality</p><h2>First fix the rows. Then answer the question.</h2><p class="dek">Every count below is reproducible from the raw extract. The three traps that change a conclusion are the UTC/IST mix around midnight and launch, refund rows carrying their own timestamps, and city aliases.</p></div>
    <p>The raw file contains <b>340,249 rows</b>. Removing <b>3,702 duplicate order rows</b> (1.09%) leaves 336,547 unique order ids; dropping <b>900 test orders</b> leaves 335,647 valid rows; excluding <b>8,661 cancelled orders</b> and separating <b>10,005 refund rows</b> leaves <b>316,981 delivered orders</b>. The arithmetic reconciles exactly: 316,981 + 10,005 + 8,661 = 335,647.</p>
    <p>Duplicates are not all identical strings: <b>2,569 pairs</b> are the same order written with a different city spelling and/or a UTC rather than IST timestamp, while <b>1,133 pairs</b> are exact repeats. Every duplicate group agrees on all business fields after canonicalisation, so keeping one row per order_id is safe. Test orders were about 0.3% of the raw file; leaving them in would inflate delivered orders by 870.</p>
    <div class="figure"><img src="../outputs/figures/fig_waterfall.png" alt="Waterfall from 340,249 raw rows to 316,981 cleaned delivered orders"><p class="fig-caption"><b>Figure 1.</b> Order reconciliation. Refund rows are separated, not deleted: they are attached to their delivered original to compute net GMV, refund rates and contribution margin.</p></div>
    <div class="callout coral"><span class="label">The refund trap</span><p>All 10,005 cleaned refunds are negative rows with a distinct <span class="code-inline">-R</span> order_id. <b>10,005/10,005 link to a delivered original</b>, in the same city, exactly <b>6 hours later</b>. If the refund row's timestamp were used, <b>4,303 refunds would switch band</b> and <b>33 would cross the launch boundary</b>. We attribute each refund to the original order's IST timestamp, city, week and experiment group.</p></div>
    <div class="callout teal"><span class="label">The timezone trap: 102,224 raw UTC rows</span><p><span class="code-inline">legacy_pos</span> timestamps are UTC (all 102,224 end in Z); <span class="code-inline">app</span> timestamps are IST wall time. Converting before deriving the band prevents <b>15,602 delivered orders</b> from being placed in the wrong band (<b>8,835</b> wrongly DAY→actually NIGHT; <b>6,767</b> wrongly NIGHT→actually DAY). <b>12,164 since-launch orders</b>, <b>171 orders around the launch boundary</b> and <b>1,242 orders in the wrong week</b> would be affected. Since night is exactly the 00:00–04:00 IST window, this is not a rounding detail.</p></div>
    <h3>City spellings: 13 raw labels → 4 cities</h3>
    <p><b>102,359 raw rows</b> carried a non-canonical spelling, case or padding; <b>20,665</b> had trailing spaces (<span class="code-inline">bengaluru </span> and <span class="code-inline">hyderabad </span>). We strip and title-case first, then map <span class="code-inline">BLR/Bangalore→Bengaluru</span>, <span class="code-inline">Bombay/mumbai→Mumbai</span>, <span class="code-inline">Gurgaon/gurugram→Gurugram</span> and <span class="code-inline">Hyd/hyderabad→Hyderabad</span>. After cleaning, city agrees between order, customer, store and rider for <b>100% of delivered rows</b>.</p>
    {city_html}
    <h3>Every issue, rows affected and the fix</h3>
    {quality_html}
    <p class="table-caption">Counts in “Before → after” use the unit shown below them. For the city-spelling row the unit is labels, not rows; the 102,359 affected rows are shown in the left column. Every other row is a row count. Full audit: <span class="code-inline">outputs/data_quality.csv</span>; city map: <span class="code-inline">outputs/city_mapping.csv</span>.</p>
    """

    # ------------------------------------------------------------- M2
    band_rows = []
    for b, r in band.iterrows():
        band_rows.append([
            f"<b>{b.title()}</b>", f"{int(r.orders):,}", f"{r.share_orders_pct:.2f}%",
            money(r.gmv, 0), money(r.discount, 0), money(r.refund_gmv, 0),
            money(r.net_gmv, 0), money(r.net_revenue, 0), money(r.aov_gmv, 2),
            f"{r.refund_rate_pct:.2f}%", f"{r.on_time_pct:.2f}%",
        ])
    revenue_table = table(
        ["Band", "Orders", "Share of orders", "GMV", "Discounts", "Refunds", "Net GMV",
         "Net revenue", "AOV", "Refund rate", "On time"],
        band_rows, cls="small-table", numeric_cols=set(range(1, 11)),
    )
    cost_rows = []
    for b, r in band.iterrows():
        cost_rows.append([
            f"<b>{b.title()}</b>", money(r.net_revenue, 0), money(r.rider_cost, 0),
            money(r.packaging_cost, 0), money(r.fixed_cost, 0), money(r.variable_cm, 0),
            money(r.contribution_margin, 0), money(r.contribution_margin_per_order, 2),
            f"{r.cm_pct_net_revenue:.1f}%",
        ])
    cost_table = table(
        ["Band", "Net revenue", "Rider", "Packaging", "Night store fixed", "Variable CM",
         "Fully-loaded CM", "CM / order", "CM % net rev"],
        cost_rows, cls="small-table", numeric_cols=set(range(1, 9)),
    )
    city_band_rows = []
    for city in ["Hyderabad", "Gurugram", "Mumbai", "Bengaluru"]:
        for b in ["day", "night"]:
            r = cb.loc[(cb.city == city) & (cb.band == b)].iloc[0]
            city_band_rows.append([
                city if b == "day" else "", b.title(), f"{int(r.orders):,}",
                money(r.net_revenue, 0), money(r.rider_cost, 0), money(r.packaging_cost, 0),
                money(r.fixed_cost, 0), money(r.variable_cm, 0), money(r.contribution_margin_per_order, 2),
                f"{r.cm_pct_net_revenue:.1f}%",
            ])
    city_band_table = table(
        ["City", "Band", "Orders", "Net revenue", "Rider", "Packaging", "Night store fixed",
         "Variable CM", "CM / order", "CM % net rev"],
        city_band_rows, cls="small-table", numeric_cols=set(range(2, 10)),
    )
    breakeven_orders = night.fixed_cost / night.variable_cm_per_order
    breakeven_increase = breakeven_orders / night.orders - 1
    breakeven_per_sn = breakeven_orders / 896
    actual_per_sn = night.orders / 896
    m2 = f"""
    <div class="section-head" id="m2"><span class="mark">M2</span><p class="eyebrow">Mandatory · Unit economics</p><h2>Night is variable-positive. It is not fully-loaded positive.</h2><p class="dek">GMV → discounts and refunds → net revenue → rider, packaging and store-night cost. Fully loaded means every supplied cost is included; “variable” stops before the store-night fixed cost.</p></div>
    <div class="callout coral"><span class="label">Short answer: are night orders margin-positive?</span><p><b>No, not after fixed store cost.</b> Night orders contribute <b>+₹45.87</b> each before fixed cost, but carry <b>₹70.23</b> of night-store cost per order, leaving <b>−₹24.36</b> fully-loaded contribution per order. Day orders make <b>+₹94.88</b>. Night's fully-loaded total is <b>−₹7.15 lakh</b>; day's is <b>+₹1.37 crore</b>.</p></div>
    <h3>Since launch: GMV to net revenue</h3>
    {revenue_table}
    <p class="table-caption"><b>Table 1.</b> Since-launch delivered orders (28 Sep–22 Nov 2026). Net revenue = 22% × (GMV − discount + refund_gmv) + delivery fee. Refund_gmv is negative; refunds reduce the 22% goods margin. “On time” is delivered_minutes ≤ promised_minutes.</p>
    <h3>Since launch: net revenue to contribution</h3>
    {cost_table}
    <p class="table-caption"><b>Table 2.</b> Fixed cost is ₹2,300 per night-enabled store-night × 16 stores × 56 nights = ₹20,60,800, allocated to 29,343 night orders. There were <b>0 empty store-nights</b> (896 scheduled = 896 with at least one delivered night order), so every rupee is allocated. Day orders carry no night-store cost.</p>
    <div class="figure"><img src="../outputs/figures/fig_margin_bridge.png" alt="Grouped bar chart of net revenue, rider, packaging, night store and contribution per order for day and night"><p class="fig-caption"><b>Figure 2.</b> Per-order bridge. Night has lower net revenue (₹110.87 vs ₹136.69), higher rider cost (₹58 vs ₹34.81 average) and carries all the fixed store cost. The negative contribution is structural at the current mix.</p></div>
    <div class="figure"><img src="../outputs/figures/fig_city_margin.png" alt="Day and night fully-loaded contribution per order for four cities"><p class="fig-caption"><b>Figure 3.</b> Fully-loaded contribution per order. Every city is strongly positive by day and negative at night. Order: worst night to best night.</p></div>
    <h3>By city and hour band</h3>
    {city_band_table}
    <p class="table-caption"><b>Table 3.</b> Since-launch. Hyderabad has the most negative contribution per night order at <b>−₹54.67</b>; Gurugram is the close runner-up at <b>−₹53.49</b> (₹1.19 apart). Mumbai −₹12.34; Bengaluru −₹4.69. The ranking is unchanged if refunds are ignored (Hyderabad −₹52.14, Gurugram −₹50.65).</p>
    <div class="two">
      <div class="box"><h4>The break-even arithmetic</h4><p>At the current variable contribution per night order (₹45.87), covering ₹20,60,800 of fixed cost needs <b>~44,929 night orders</b> — <b>{breakeven_increase*100:.0f}% more</b> than the 29,343 delivered since launch. That is <b>{breakeven_per_sn:.1f} orders per store-night</b>, against <b>{actual_per_sn:.1f}</b> today. This is a density problem before it is a pricing problem.</p></div>
      <div class="box teal"><h4>The useful nuance</h4><p>The average night order is not a cash leak at the margin: once stores are open, it adds <b>₹45.87</b>. The loss comes from opening 16 stores for 56 nights and spreading ₹20.61 lakh over too few orders. Any offer that adds orders can help <i>only if</i> the incremental contribution exceeds the fee or discount it gives away. Blanket free delivery did not.</p></div>
    </div>
    <div class="callout"><span class="label">M2 answer</span><p><b>Night orders are not margin-positive on a fully-loaded basis; no city is.</b> They are variable-positive before store fixed cost. The decisive management lever is contribution per store-night, not order count.</p></div>
    """

    # ------------------------------------------------------------- M4
    balance_rows = []
    for c in ["Assigned users (n)", "pre_orders", "pre_gmv", "tenure_days"]:
        r = balance.loc[balance.covariate.eq(c)].iloc[0]
        if c == "Assigned users (n)":
            balance_rows.append(["Assigned users (n)", f"{int(r.control):,}", f"{int(r.free_delivery):,}", "—", "—", pdisp(r.p_value)])
        else:
            pretty = {"pre_orders": "Pre-period delivered orders / user", "pre_gmv": "Pre-period GMV / user (₹)", "tenure_days": "Sign-up tenure (days)"}[c]
            balance_rows.append([pretty, f"{r.control_mean:,.3f}", f"{r.free_delivery_mean:,.3f}", signed(r.smd, 3), pdisp(r.p_value), ""])
    balance_table = table(
        ["Balance check", "Control", "Free delivery", "SMD", "p-value", "Split-test p"],
        balance_rows, cls="small-table", numeric_cols={1, 2, 3, 4, 5},
    )
    effect_rows = []
    primary = [
        "conversion", "orders_per_assigned_user", "aov_gmv", "net_aov",
        "variable_cm_per_order", "variable_cm_per_assigned_user",
        "contribution_margin_per_order",
    ]
    for m in primary:
        e = eff.loc[m]
        rel = "—"
        if e.relative_lift_pct is not None and abs(e.relative_lift_pct) > 0.00001 and e.control > 0:
            rel = f"{e.relative_lift_pct:+.1f}%".replace("-", "−")
        if m == "conversion":
            rel = f"{e.relative_lift_pct:+.1f}%".replace("-", "−")
        highlight = "hl" if m in {"orders_per_assigned_user", "variable_cm_per_assigned_user", "conversion"} else ""
        effect_rows.append((highlight, [
            f"<b>{eff_label(m)}</b>", effect_value(e, e.control), effect_value(e, e.free_delivery),
            f'<span class="{"neg" if e.difference < 0 else ("pos" if e.p_value < 0.05 else "")}">{effect_diff(e)}</span>',
            effect_ci(e), pdisp(e.p_value), rel,
        ]))
    effects_table = table(
        ["Outcome (free − control)", "Control", "Free delivery", "Effect", "95% CI", "p-value", "Relative"],
        effect_rows, cls="small-table", numeric_cols={1, 2, 3, 4, 5, 6},
    )
    # Weekly novelty table.
    wk_rows = []
    for w in range(9, 17):
        c = weekly.loc[(weekly.week.eq(w)) & (weekly.experiment_group.eq("control"))].iloc[0]
        t = weekly.loc[(weekly.week.eq(w)) & (weekly.experiment_group.eq("free_delivery"))].iloc[0]
        wk_rows.append([
            f"W{w}", f"{c.orders_per_assigned_user:.4f}", f"{t.orders_per_assigned_user:.4f}",
            signed(t.orders_per_assigned_user - c.orders_per_assigned_user, 4),
            f"{c.conversion_pct:.2f}%", f"{t.conversion_pct:.2f}%",
            pp_signed(t.conversion_pct - c.conversion_pct, 2),
            smoney(t.aov_gmv - c.aov_gmv, 2),
        ])
    weekly_table = table(
        ["Week", "Control orders/user", "Free orders/user", "Orders gap", "Control buyer rate", "Free buyer rate", "Buyer-rate gap", "AOV gap"],
        wk_rows, cls="tiny-table", numeric_cols=set(range(1, 8)),
    )
    # Balance paragraph / adjusted and placebo values.
    nfreq = n("weekly_night_orders_per_assigned_user")
    nbuy = n("weekly_night_buyer_rate")
    naov = n("night_aov_gmv")
    nprofit = n("weekly_night_variable_cm_per_assigned_user_inr")
    af = adj("night_orders_per_assigned_user")
    ac = adj("night_any_order_conversion")
    ap = adj("night_variable_cm_per_assigned_user")
    da = placebo.loc["aov_gmv"]; dfreq = placebo.loc["orders_per_assigned_user"]; dconv = placebo.loc["conversion"]
    shortfall = eff.loc["variable_cm_per_assigned_user", "difference"] * summ.loc["free_delivery", "assigned_users"]
    total_obs_diff = (summ.loc["free_delivery", "variable_cm"] - summ.loc["control", "variable_cm"] / summ.loc["control", "users"] * summ.loc["free_delivery", "users"]) if False else shortfall
    e_orders = decay["orders_per_assigned_user"]; e_conv = decay["conversion_pp"]
    m4 = f"""
    <div class="section-head" id="m4"><span class="mark">M4</span><p class="eyebrow">Mandatory · Experiment readout</p><h2>Free delivery buys frequency. It does not buy profitable growth.</h2><p class="dek">Customer-level intention-to-treat readout of the night free-delivery offer: 42,000 customers assigned 28 Sep 2026, followed for weeks 9–16. Confidence intervals use 5,000 stratified customer-bootstrap resamples (seed 20261223).</p></div>
    <div class="verdict-band">
      <div class="box teal"><h4>Frequency</h4><span class="big pos">+0.0966</span><p class="small">night orders per assigned user<br><b>+14.9%</b> · 95% CI [0.0675, 0.1250] · p&lt;0.001</p></div>
      <div class="box"><h4>Conversion</h4><span class="big">+0.35 pp</span><p class="small">21.18% → 21.53%<br>95% CI [−0.41, +1.11] pp · p=0.366 · not significant</p></div>
      <div class="box"><h4>AOV · GMV / order</h4><span class="big">+₹0.99</span><p class="small">₹474.54 → ₹475.54<br>95% CI [−₹4.10, +₹6.26] · p=0.710 · not significant</p></div>
      <div class="box coral"><h4>Variable CM / assigned user</h4><span class="big neg">−₹12.73</span><p class="small">₹38.44 → ₹25.71<br>95% CI [−₹14.39, −₹11.17] · p&lt;0.001 · −33.1%</p></div>
    </div>
    <p>Design: 20,902 control and 21,098 free delivery, assigned at the customer level on 28 Sep. Treatment is exactly the night delivery-fee waiver: all <b>15,754</b> treated night orders paid ₹0 delivery, all <b>13,589</b> control night orders paid ₹25; day orders paid ₹15 in both arms. All assigned customers remain in the denominator, including zero-order users. No pre-launch night orders exist because night delivery launched in week 9.</p>
    <h3>Was randomisation credible?</h3>
    {balance_table}
    <p class="table-caption"><b>Table 4.</b> Pre-period is weeks 1–8. SMD is the standardised mean difference using pooled SD; city mix is balanced (2×4 χ² p=0.492). Tenure is statistically detectable only because n = 42,000 and is immaterial in size (SMD −0.026, a 3.0-day difference). There is no night pre-period to test a night pre-trend.</p>
    <h3>Primary ITT effects</h3>
    {effects_table}
    <p class="table-caption"><b>Table 5.</b> Effect = free delivery − control. CIs and p-values from 5,000 stratified customer-bootstrap resamples (two-sided normal p from bootstrap SE); conversion unit is percentage points. Relative lift is omitted where the control mean is non-positive. The fully-loaded CM/assigned-user row is included in the CSV for completeness but is not decision-relevant because fixed cost is constant across arms.</p>
    <div class="callout coral"><span class="label">Reading the table</span><p><b>Volume responds; wallet share and basket do not.</b> Free delivery adds 0.0966 night orders per assigned user, yet 95% of that is intensive-margin frequency among existing users — conversion is flat. Each extra order comes with a ₹25 fee given up, so variable CM per order falls from ₹59.13 to ₹34.43 and variable CM per assigned user falls from ₹38.44 to ₹25.71. On the 21,098 treated customers, that is about <b>−₹2.69 lakh</b> of variable contribution over eight weeks versus control economics. Fully-loaded CM/order is −₹11.17 in control and −₹35.74 in free delivery (difference −₹24.57, 95% CI −26.13 to −22.99).</p></div>
    <div class="figure"><img src="../outputs/figures/fig_novelty.png" alt="Weekly night orders per assigned user and the treatment-control gap, weeks 9 to 16"><p class="fig-caption"><b>Figure 4.</b> Novelty check. Weekly night orders per assigned user (left) and the free-minus-control gap (right). The gap is +0.0290 in W9, falls to +0.0061 by W15 and is approximately zero in W16.</p></div>
    <h3>Novelty: the lift is front-loaded</h3>
    <p>The weekly frequency gap averages <b>+{e_orders['week_9_10_mean']:.4f}</b> orders/user in W9–10 and <b>+{e_orders['week_11_16_mean']:.4f}</b> in W11–16 — a <b>{abs(e_orders['fade_pct_of_early']):.0f}% fade</b>. The weekly buyer-rate gap falls from +1.96 pp in W9 to −0.24 pp in W16 (early average +{e_conv['week_9_10_mean']:.2f} pp vs +{e_conv['week_11_16_mean']:.2f} pp late). Formal treated×week interactions on the user-week panel are negative and strongly significant for both frequency (<b>{nfreq.weekly_change_in_effect:.5f}</b> orders/user/week, p&lt;0.001) and buyer rate (<b>{nbuy.weekly_change_in_effect:.3f} pp/week, p&lt;0.001). AOV has no trend (interaction p={naov.p_value:.3f}), and variable CM per assigned user becomes more negative (interaction {smoney(nprofit.weekly_change_in_effect, 3)}/week, p&lt;0.001). The eight-week average therefore overstates a steady-state effect.</p>
    {weekly_table}
    <p class="table-caption"><b>Table 6.</b> Weekly novelty table. Buyer rate is weekly buyers / all assigned users in that arm; users can buy in multiple weeks. Orders/user and buyer-rate values are descriptive; formal novelty tests use the full user-week panel with cluster-robust standard errors.</p>
    <div class="two">
      <div class="box"><h4>Robustness: randomisation and adjustment</h4><p>Adjusted for pre-period orders, pre-period GMV, tenure and city, the frequency effect is <b>+{af.effect:.4f}</b> (95% CI {signed(af.ci_low,4)} to {signed(af.ci_high,4)}), conversion <b>{signed(ac.effect,4)}</b> (p={ac.p_value:.3f}), and variable CM/user <b>{smoney(ap.effect)}</b> (95% CI {smoney(ap.ci_low)} to {smoney(ap.ci_high)}). The conclusions do not change. See <span class="code-inline">outputs/experiment_adjusted.csv</span>.</p></div>
      <div class="box teal"><h4>Robustness: day is a clean placebo</h4><p>Day orders per assigned user: 3.421 vs 3.454, difference +{dfreq.difference:.3f} (95% CI {dfreq.ci_low:.3f} to {dfreq.ci_high:.3f}); day conversion difference +{dconv.difference:.2f} pp (p={dconv.p_value:.3f}); day AOV difference {smoney(da.difference)} (p={da.p_value:.3f}). None is significant; night-to-day spillover is not a concern.</p></div>
    </div>
    <div class="callout"><span class="label">What could change the decision</span><p>Free delivery could be value-creating if a partner funds the ₹25 fee, a minimum-basket rule adds about ₹112 of AOV per order at the 22% goods margin, or the store-night network can be operated at materially lower fixed cost. Those are testable alternatives; the blanket waiver as run is not.</p></div>
    """

    # ------------------------------------------------------------- M3
    answers_rows = []
    for a in answers:
        answers_rows.append([
            f"<b>Q{a['q']}</b>", esc(a["question"]),
            f"{esc(a['answer'])}",
        ])
    answers_table = table(
        ["#", "Question", "Answer"],
        answers_rows, cls="small-table", numeric_cols=set(),
    )
    m3 = f"""
    <div class="section-head" id="m3"><span class="mark">M3</span><p class="eyebrow">Mandatory · The 12 answers</p><h2>The 12 business questions, answered with their queries.</h2><p class="dek">All answers use cleaned delivered orders. Every number is produced by <span class="code-inline">sql/queries.sql</span>; the full query for each row is reproduced in Appendix A and in <span class="code-inline">outputs/answer_table.csv</span> (SQL included).</p></div>
    {answers_table}
    <p class="table-caption"><b>Table 7.</b> Answer table. Q2 net GMV ranking: Bengaluru → Mumbai → Gurugram → Hyderabad. Q7 is close: Hyderabad −₹54.67 vs Gurugram −₹53.49 per night order. Q12 denominators are all assigned users in each arm, not only buyers.</p>
    """

    # ------------------------------------------------------------- M5
    m5 = f"""
    <div class="section-head" id="m5"><span class="mark">M5</span><p class="eyebrow">Mandatory · Live dashboard</p><h2>A decision room, not a screenshot of one.</h2><p class="dek">The live dashboard runs all calculations in the browser from the cleaned order extract and a compact analysis file. It is hosted on GitHub Pages and linked from the repository.</p></div>
    <div class="dashboard-frame"><img src="../screenshots/dashboard-cover.png" alt="Screenshot of the Zippto Night Owl dashboard showing the hero recommendation, filters, KPI cards, weekly and city charts and order explorer"></div>
    <p class="dashboard-note"><b>Live URL:</b> <a href="{PUBLIC}/dashboard/">{PUBLIC}/dashboard/</a> — no login, no server back end; 316,981 orders load client-side. The screenshot shows the initial view at 1440 px.</p>
    <div class="two">
      <div><h3>Filters</h3><ul class="checklist plain">
        <li><b>City</b> — Bengaluru, Gurugram, Hyderabad, Mumbai or all.</li>
        <li><b>Hour band</b> — night [00:00, 04:00) IST, day or both.</li>
        <li><b>Week</b> — weeks 1–16, with date-range labels.</li>
        <li><b>Experiment group</b> — free delivery, control or unassigned pre-launch.</li>
      </ul><h3>Metrics that respond to every filter</h3><ul class="checklist plain"><li>Delivered orders, GMV, AOV and fully-loaded contribution margin per order.</li><li>Repeat rate (customers with ≥2 orders in the selected slice / customers with ≥1).</li><li>On-time %, refund rate, net GMV, total contribution and average delivery-fee economics.</li></ul></div>
      <div><h3>Drill-down</h3><ul class="checklist plain">
        <li>Click a <b>week bar</b> to filter the page to that week; click again to clear.</li>
        <li>Click a <b>city bar or label</b> to filter to that city.</li>
        <li>The <b>Order explorer</b> lists every matching order with sort, search, pagination and CSV export.</li>
        <li>Open any order to see its <b>GMV-to-contribution bridge</b>, timestamps, rider/store ids and promise performance.</li>
        <li>Dedicated tabs show the full experiment readout, the 12 answers with SQL, and the method/quality audit.</li>
      </ul><div class="box navy"><h4>Meaning of the margin card</h4><p class="small">“Contribution margin / order” is fully loaded: net revenue after discounts/refunds, minus rider, ₹7 packaging and allocated ₹2,300 store-night cost. The filter-level repeat rate is a slice statistic, not the same as the Q8 “since launch, night only” answer unless those filters are selected.</p></div></div>
    </div>
    """

    # ------------------------------------------------------------- M6
    memo_html = memo_body()
    m6 = f"""
    <div class="section-head" id="m6"><span class="mark">M6</span><p class="eyebrow">Mandatory · CFO memo</p><h2>One page. One decision. Three pieces of evidence.</h2><p class="dek">Also issued as a standalone one-page PDF: <a href="{PUBLIC}/report/Zippto_CFO_Memo_1page.pdf">Zippto_CFO_Memo_1page.pdf</a>. The memo is reproduced here so the report is self-contained.</p></div>
    <div class="memo-page">{memo_html}</div>
    """

    # ------------------------------------------------------------- M7
    m7 = f"""
    <div class="section-head" id="m7"><span class="mark">M7</span><p class="eyebrow">Mandatory · AI judgement &amp; limits</p><h2>Where AI helped, how it was checked, and where it was wrong.</h2><p class="dek">AI was used as an implementation and reasoning accelerator, not as an authority. Every figure is traceable to code, a query and a validation check.</p></div>
    <div class="ai-grid">
      <div class="ai-box"><h3>Where AI helped</h3><p>AI profiled 340k raw rows, drafted the reproducible cleaning and cost pipeline, wrote the 12 DuckDB queries, the customer-bootstrap and adjusted regressions, the browser dashboard and the first draft of the narrative. It also helped surface the central operational story: variable night orders are positive, but the ₹20.61 lakh store-night fixed cost turns them negative. Its most useful contribution was breadth — testing city, time, refund, store-night and experiment consistency checks quickly.</p></div>
      <div class="ai-box"><h3>How I checked it</h3><p>I reconciled the raw-to-delivered waterfall; asserted every duplicate group agrees on all business fields after canonicalisation; checked that 10,005/10,005 refunds link to delivered originals and sit exactly 6h later; tied fixed cost to 896 store-nights × ₹2,300; validated city against customer, store and rider dimensions; cross-checked SQL answers against pandas; compared bootstrap estimates with cluster-robust adjusted regressions; and exercised filters, chart-click drill-down, order drawer and tabs in headless Edge. The report and dashboard use the same generated outputs.</p></div>
      <div class="ai-box wrong"><h3>One place it was wrong</h3><p>The first placebo bootstrap forgot to restrict day orders to the post-launch period. It reported <b>6.84 day orders per assigned user and 94.7% day conversion</b>, which is impossible against a 20,902-user arm and contradicted the headline day table. I caught it by reconciling the placebo to the group summary, added the <span class="code-inline">since_launch</span> filter to both arms, and reran every output. Correct values: <b>3.42 vs 3.45 day orders/user and 86.5% day conversion</b>. An earlier city audit also missed trailing whitespace and falsely showed 21,532 order↔customer mismatches; after trimming, zero remain.</p></div>
    </div>
    <h3>Limitations and what they mean for the decision</h3>
    <div class="two">
      <div><ul class="checklist warn">
        <li><b>No night baseline.</b> Night delivery launched in week 9, so there is no pre-launch night outcome for a difference-in-differences. Randomisation and day placebo support causality; the weekly fade is consistent with novelty/fatigue, not the only possible explanation.</li>
        <li><b>Eight weeks is short.</b> W16 is the only clean end-point with no material frequency gap; longer follow-up is needed to distinguish fatigue from seasonality or a permanent habit shift in a subset.</li>
        <li><b>Fixed-cost allocation is managerial, not causal per order.</b> The ₹2,300 store-night cost is real for the footprint studied (all 896 store-nights had orders) but may be avoidable if stores can close or contracts change. The per-assigned-user experiment results therefore focus on variable contribution.</li>
      </ul></div>
      <div><ul class="checklist warn">
        <li><b>Supplied cost sheet only.</b> Corporate overhead, payment fees, marketing, support and any rider-incentive or refund-processing costs are outside the calculation. If anything, they make fully-loaded night economics worse.</li>
        <li><b>Refund policy.</b> Refund rows reverse 22% of GMV but not the original delivery fee, rider or packaging cost, reflecting what the supplied rows contain. This is conservative for the delivered order cohort and is disclosed in the method.</li>
        <li><b>External validity.</b> One brand extract, one 16-week window, four cities, 42,000 existing customers. A partner-funded offer, different city density, new-customer acquisition or a competitor response could change the level of the economics.</li>
      </ul></div>
    </div>
    <div class="callout navy"><span class="label">Reproducibility</span><p>Run <span class="code-inline">python src/pipeline.py</span> → <span class="code-inline">python src/analysis.py</span> → <span class="code-inline">python src/export_dashboard.py</span> → <span class="code-inline">python src/build_charts.py</span> → <span class="code-inline">python src/build_report.py</span>. Raw inputs are preserved in <span class="code-inline">data/raw/</span>; audits are in <span class="code-inline">outputs/data_quality.csv</span>; the live dashboard is <a href="{PUBLIC}/dashboard/">{PUBLIC}/dashboard/</a>; the public repo is <a href="{REPO}">{REPO}</a>.</p></div>
    """

    # --------------------------------------------------------- Appendix A
    appendix_parts = [
        '<section class="new-page"><div class="section-head" id="appendix"><span class="mark">A</span><p class="eyebrow">Appendix A · Reproducible SQL</p><h2>The query behind every answer.</h2><p class="dek">Executable DuckDB SQL, copied verbatim from <span class="code-inline">sql/queries.sql</span>. Q10 and Q11 read the raw CSV intentionally; all other queries read the cleaned delivered table produced by <span class="code-inline">src/pipeline.py</span>.</p></div>'
    ]
    for a in answers:
        appendix_parts.append(
            f'<div class="query-block"><h3>Q{a["q"]} — {esc(a["question"])}</h3>'
            f'<p class="qanswer"><b>Answer:</b> {esc(a["answer"])}</p>'
            f'<pre>{esc(a["sql"])}</pre></div>'
        )
    appendix_parts.append("</section>")
    appendix = "".join(appendix_parts)

    # ----------------------------------------------------------- assemble
    html = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Zippto Night Owl — Decision Report</title>
<link rel="stylesheet" href="report.css">
</head>
<body>
{cover}
{new_page(summary)}
{new_page(m1)}
{new_page(m2)}
{new_page(m4)}
{new_page(m3)}
{new_page(m5)}
{new_page(m6)}
{new_page(m7)}
{appendix}
</body>
</html>"""
    return html


def main() -> None:
    REPORT.mkdir(parents=True, exist_ok=True)
    SHOTS.mkdir(parents=True, exist_ok=True)
    html = build_html()
    (REPORT / "index.html").write_text(html, encoding="utf-8")
    memo_html = f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Zippto Night Owl — CFO Memo</title><link rel="stylesheet" href="report.css"><style>@page {{ size: A4; margin: 12mm 13mm 12mm 13mm; }} body {{ background:#fffdf9; }} .memo-page {{ border:0; padding:0; background:transparent; }}</style></head><body><div class="memo-page">{memo_body()}</div></body></html>"""
    (REPORT / "memo.html").write_text(memo_html, encoding="utf-8")

    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=str(EXE), headless=True, args=["--no-sandbox"])
        # Dashboard screenshot at the initial, unfiltered state.
        page = browser.new_page(viewport={"width": 1440, "height": 1100}, device_scale_factor=1)
        page.goto("http://127.0.0.1:8765/dashboard/", wait_until="load", timeout=90000)
        page.wait_for_selector("#app:not([hidden])", timeout=90000)
        page.wait_for_timeout(600)
        page.evaluate("window.scrollTo(0, 0)")
        page.wait_for_timeout(200)
        page.screenshot(path=str(SHOTS / "dashboard-cover.png"), full_page=False)
        page.close()

        # Full report.
        page = browser.new_page(viewport={"width": 1000, "height": 1400})
        page.goto("http://127.0.0.1:8765/report/index.html", wait_until="networkidle", timeout=90000)
        page.wait_for_timeout(500)
        page.pdf(
            path=str(REPORT / "Zippto_Night_Owl_Report.pdf"),
            prefer_css_page_size=True,
            print_background=True,
            display_header_footer=False,
        )
        page.close()

        # Standalone one-page memo.
        page = browser.new_page(viewport={"width": 1000, "height": 1400})
        page.goto("http://127.0.0.1:8765/report/memo.html", wait_until="networkidle", timeout=90000)
        page.wait_for_timeout(300)
        page.pdf(
            path=str(REPORT / "Zippto_CFO_Memo_1page.pdf"),
            prefer_css_page_size=True,
            print_background=True,
            display_header_footer=False,
        )
        page.close()
        browser.close()

    report_pages = len(PdfReader(REPORT / "Zippto_Night_Owl_Report.pdf").pages)
    memo_pages = len(PdfReader(REPORT / "Zippto_CFO_Memo_1page.pdf").pages)
    print(f"Report pages: {report_pages}; memo pages: {memo_pages}")
    print("Wrote", REPORT / "Zippto_Night_Owl_Report.pdf")
    print("Wrote", REPORT / "Zippto_CFO_Memo_1page.pdf")
    if memo_pages != 1:
        print("WARNING: CFO memo is not one page")


if __name__ == "__main__":
    main()
