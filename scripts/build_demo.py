"""Build docs/index.html from results/summary.json. Run scripts/demo_chrome.py after it."""

from __future__ import annotations

import html
import json
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
S = json.loads((ROOT / "results/summary.json").read_text(encoding="utf-8"))["cohorts"]
COUNTRY = {"DE": "Germany", "AT": "Austria", "NO": "Norway"}
ORDER = [c for c in ("today", "2019") if c in S] + [c for c in S if c not in ("today", "2019")]
LABEL = {c: ("Published today" if c == "today" else f"Published around {c}") for c in ORDER}


def e(x) -> str:
    return html.escape(str(x if x is not None else ""))


def day(ts: str | None) -> str:
    if not ts:
        return ""
    try:
        return datetime.fromisoformat(ts.replace("Z", "+00:00")).strftime("%b %-d, %Y")
    except ValueError:
        return ts[:10]


ALL = [r for c in ORDER for r in S[c]["records"]]
checked_day = day(max((r["checked_at"] or "") for r in ALL)) if ALL else ""
review = [r for r in ALL if r["action"] == "Review"]
retry = [r for r in ALL if r["action"] == "Retry"]
auto = [r for r in ALL if r["action"] == "Auto"]
changes = [r for r in ALL if r["tax_changes"]]
cost = round(sum(S[c]["model_meta"].get("cost_usd") or 0 for c in ORDER), 2)
runs = S[ORDER[0]]["model_meta"].get("runs")
old = [c for c in ORDER if c != "today"]
OLD = S[old[0]] if old else None

# Signature visual: the same funnel for each cohort, bars side by side, to scale.
steps = [
    ("Companies in the list", "companies"),
    ("Legal notice shows an ID", "page_with_id"),
    (f"Claude's {runs} reads agree", "extracted"),
    ("Right shape (format check)", "format_valid"),
    ("Confirmed by the authority today", "authority_valid"),
]
W, ROW = 640, 46
top = max(S[c]["funnel"]["companies"] for c in ORDER) or 1
svg = [f'<svg viewBox="0 0 {W} {len(steps) * ROW + 30}" role="img" aria-label="Funnel for each list, from companies to IDs confirmed by the tax authority">']
for j, c in enumerate(ORDER):
    x = 240 + j * 150
    svg.append(f'<rect x="{x}" y="4" width="10" height="10" rx="2" fill="{"var(--ink)" if j == 0 else "var(--ink-2)"}"/><text x="{x + 16}" y="13" class="fl">{e(LABEL[c])}</text>')
for i, (label, k) in enumerate(steps):
    y = 26 + i * ROW
    svg.append(f'<text x="0" y="{y + 18}" class="fl">{e(label)}</text>')
    for j, c in enumerate(ORDER):
        v = S[c]["funnel"][k]
        w = max(2, round(330 * v / top))
        last = i == len(steps) - 1
        fill = "var(--green)" if last and j == 0 else ("var(--green-deep)" if last else ("var(--ink)" if j == 0 else "var(--ink-2)"))
        svg.append(f'<rect x="240" y="{y + 2 + j * 18}" width="{w}" height="14" rx="3" fill="{fill}"/>')
        svg.append(f'<text x="{240 + w + 6}" y="{y + 13 + j * 18}" class="fn">{v}</text>')
svg.append("</svg>")
funnel_svg = "".join(svg)


def tile_data(r: dict) -> dict:
    return {k: r.get(k) for k in ("key", "cohort", "archived_at", "published_today", "country", "company", "page", "as_printed", "label", "normalized", "legal_name", "registry_name",
                                   "name_check", "checksum_ok", "format_status", "authority", "authority_status", "proof",
                                   "desk_status", "reverse_charge", "format_reverse_charge", "tax_changes", "action", "reasons",
                                   "invoice_note", "user_error")}


rows = []
for r in sorted(ALL, key=lambda r: ({"Review": 0, "Retry": 1, "Auto": 2}[r["action"]], ORDER.index(r["cohort"]), r["country"], r["company"].lower())):
    reasons = " ".join(r["reasons"]) or ("Confirmed; nothing about the tax changes." if r["action"] == "Auto" else "Authority did not answer; keeps its status and is checked again.")
    rows.append(
        f'<tr data-a="{e(r["action"])}"><td>{e(r["company"])}<div class="ch">{e(COUNTRY[r["country"]])}, {e(LABEL[r["cohort"]].lower())}</div></td>'
        f'<td class="n">{e(r["as_printed"])}</td><td>{e(r["format_status"])}</td>'
        f'<td>{e(r["desk_status"])}<div class="ch">{e(r["authority"])}: {e(r["authority_status"])}</div></td>'
        f'<td><span class="act act-{e(r["action"].lower())}">{e(r["action"])}</span><div class="why">{e(reasons)}</div></td></tr>'
    )

queue = []
for r in review:
    src = f' <a href="https://web.archive.org/web/{r["archived_at"]}/{r["page"].split("#")[0]}">archived page</a>' if r.get("archived_at") else ""
    queue.append(
        f'<div class="qi"><div class="qh"><b>{e(r["company"])}</b><span class="n">{e(r["normalized"])}</span></div>'
        f'<p>{e(" ".join(r["reasons"]))}</p>'
        f'<p class="ch">{e(LABEL[r["cohort"]])}.{src} Registry name: {e(r["registry_name"] or "not returned")}. Name on the page: {e(r["legal_name"] or "not found")}.</p>'
        f'<p class="ch">If approved, invoices say: {e(r["invoice_note"])}</p></div>'
    )
queue_html = "".join(queue) or '<p class="note">Nothing needs a person this run.</p>'

per_country = []
for c in ORDER:
    for cc, d in S[c]["by_country"].items():
        st = d["statuses"]
        per_country.append(
            f'<tr><td>{COUNTRY[cc]}<div class="ch">{e(LABEL[c])}</div></td><td class="n">{d["companies"]}</td><td class="n">{d["checked"]}</td>'
            f'<td class="n">{st.get("VALID", 0)}</td><td class="n">{d["checked"] - st.get("VALID", 0)}</td>'
            f'<td class="n">{d["actions"].get("Review", 0)}</td></tr>'
        )

desc = (f"Checked {len(ALL)} published VAT and tax IDs live with VIES and the Brønnøysund register: "
        f"{sum(1 for r in ALL if r['authority_status'] == 'VALID')} confirmed, {len(changes)} would change the tax on an invoice.")

page = f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Tax ID desk</title>
<meta name="description" content="{e(desc)}">
<style>
.head{{padding:8px 0 0}}.head h1{{margin:40px 0 14px}}.head .lead{{max-width:40em}}
.verdict{{margin:36px 0 0;border:1px solid var(--rule);border-radius:16px;background:#f7f7f5;overflow:hidden}}
.vhead{{display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:12px 24px;padding:18px 24px;border-bottom:1px solid var(--rule)}}
.vhead h2{{all:unset;font:300 22px/1.2 var(--serif)}}
.segs{{display:flex;flex-wrap:wrap;gap:8px}}.cnote{{margin:0;padding:12px 24px 0;color:var(--ink-2);font-size:14px;max-width:60em}}
.seg{{display:flex;width:fit-content;max-width:100%;flex-wrap:wrap;gap:2px;padding:3px;border:1px solid var(--rule);border-radius:999px;background:var(--paper)}}
.seg button{{white-space:nowrap;min-height:34px;padding:0 14px;border:0;border-radius:999px;background:transparent;color:var(--ink-2);font:500 14px/1 var(--sans);cursor:pointer}}
.seg button span{{font-weight:400;opacity:.8}}
.seg button[aria-checked=true]{{background:var(--ink);color:var(--paper)}}
.sumbar{{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));border-bottom:1px solid var(--rule)}}
.sumbar div{{padding:16px 24px}}.sumbar div+div{{border-left:1px solid var(--rule-soft)}}
.sumbar b{{display:block;font:300 40px/1 var(--serif);font-variant-numeric:tabular-nums}}
.sumbar span{{display:block;color:var(--ink-2);font-size:13px;margin-top:6px;line-height:1.35}}
.board{{display:grid;grid-template-columns:repeat(auto-fill,minmax(150px,1fr));gap:8px;padding:18px 24px}}
.tile{{all:unset;box-sizing:border-box;cursor:pointer;border:1.5px solid var(--rule);border-radius:10px;background:var(--paper);padding:10px 12px;min-height:64px}}
.tile b{{display:block;font:500 13px/1.25 var(--sans)}}
.tile span{{display:block;font:400 11.5px/1.3 var(--mono);color:var(--ink-2);margin-top:4px}}
.tile.ok{{background:var(--green-wash);border-color:var(--green)}}
.tile.bad{{background:var(--ink);border-color:var(--ink);color:var(--paper)}}.tile.bad span{{color:rgb(255 255 255/.75)}}
.tile.wait{{background:repeating-linear-gradient(135deg,var(--paper) 0 6px,#ececea 6px 8px);border-style:dashed;border-color:var(--ink-2)}}
.tile.chg{{outline:2px solid var(--ink);outline-offset:2px}}
.tile:focus-visible,.tile.sel{{box-shadow:0 0 0 3px var(--ink)}}
.detail{{margin:0 24px 18px;border:1px solid var(--rule);border-radius:12px;background:var(--paper);padding:16px 18px;font-size:14px}}
.detail h3{{margin:0 0 8px;font:300 20px/1.2 var(--serif)}}
.detail dl{{display:grid;grid-template-columns:11em minmax(0,1fr);gap:6px 14px;margin:0}}
.detail dt{{color:var(--ink-2)}}.detail dd{{margin:0;overflow-wrap:anywhere}}
.legend{{display:flex;flex-wrap:wrap;gap:6px 20px;padding:14px 24px;border-top:1px solid var(--rule);color:var(--ink-2);font-size:13px}}
.legend span{{display:inline-flex;align-items:center;gap:8px}}
.legend i{{width:14px;height:14px;border-radius:3px;border:1.5px solid var(--rule)}}
.legend .ok{{background:var(--green-wash);border-color:var(--green)}}.legend .bad{{background:var(--ink);border-color:var(--ink)}}
.legend .wait{{background:repeating-linear-gradient(135deg,var(--paper) 0 3px,#ececea 3px 4px);border-style:dashed;border-color:var(--ink-2)}}
.legend .chg{{outline:2px solid var(--ink);outline-offset:1px}}
.layout{{display:grid;grid-template-columns:minmax(0,1fr) 270px;gap:56px;align-items:start;margin-top:8px}}
.side{{position:sticky;top:24px;margin-top:64px;display:grid;gap:22px;font-size:14px;color:var(--ink-2)}}
.side h3{{margin:0 0 6px;font:500 13px/1.3 var(--sans);color:var(--ink)}}.side p{{margin:0}}
.side nav a{{display:block;padding:5px 0;color:var(--ink-2);text-decoration:none;border-bottom:1px solid var(--rule-soft)}}
.side pre{{font-size:12px;margin:6px 0 0;white-space:pre-wrap}}
.point{{font-size:17px;max-width:40em}}
.note{{color:var(--ink-2);font-size:15px;max-width:44em}}
.n{{font-family:var(--mono);font-size:13px}}
.ch{{font-size:13px;color:var(--ink-2);margin-top:4px}}
.why{{font-size:13px;color:var(--ink-2);margin-top:4px;max-width:300px}}
.act{{font:500 12px/1 var(--mono);padding:4px 8px;border-radius:999px;border:1px solid var(--rule);white-space:nowrap}}
.act-auto{{background:var(--green-wash);color:var(--green);border-color:var(--green-wash)}}
.act-review{{background:var(--ink);color:var(--paper);border-color:var(--ink)}}
.act-retry{{border-style:dashed}}
.qi{{border:1px solid var(--rule);border-radius:16px;background:#f7f7f5;padding:16px 20px;margin:0 0 10px}}
.qi p{{margin:6px 0 0;font-size:15px}}
.qh{{display:flex;flex-wrap:wrap;justify-content:space-between;gap:8px}}.qh b{{font:300 20px/1.2 var(--serif)}}
.rule2{{display:grid;grid-template-columns:1fr 1fr;gap:16px}}
.rule2 div{{border:1px solid var(--rule);border-radius:16px;padding:20px 22px;background:#f7f7f5}}
.rule2 div:last-child{{background:var(--ink);color:var(--paper);border-color:var(--ink)}}
.rule2 h3{{margin:0 0 6px;font:300 22px/1.2 var(--serif)}}.rule2 ul{{margin:0;padding-left:18px;font-size:15px}}
.fl{{font:400 13px var(--sans);fill:var(--ink-2)}}.fn{{font:400 13px var(--mono);fill:var(--ink);font-variant-numeric:tabular-nums}}
.chart{{max-width:640px}}
.scroll{{overflow-x:auto}}
#rows tr[hidden]{{display:none}}
details.all summary{{cursor:pointer;font:500 14px/1 var(--sans);padding:12px 0}}
@media (max-width:1000px){{.layout{{grid-template-columns:minmax(0,1fr);gap:0}}.side{{position:static;margin-top:48px}}.rule2{{grid-template-columns:1fr}}}}
@media (max-width:640px){{.seg button{{padding:0 10px;font-size:13px}}.sumbar{{grid-template-columns:1fr 1fr}}.sumbar div:nth-child(3){{border-left:0}}.sumbar div:nth-child(n+3){{border-top:1px solid var(--rule-soft)}}
.board{{padding:14px 16px;grid-template-columns:repeat(2,minmax(0,1fr))}}.vhead,.legend{{padding:14px 16px}}.detail{{margin:0 16px 14px}}.detail dl{{grid-template-columns:1fr}}.detail dt{{margin-top:6px}}}}
</style></head><body><main>
<div class="head">
<h1>Tax ID desk</h1>
<p class="lead">Takes business buyers' VAT and tax IDs, cleans them up, checks each one live with the tax authority (the EU's VIES service and Norway's Brønnøysund register), and works out whether reverse charge holds and what each invoice should say. Anything that would change invoices already sent, or an ID that no longer matches the buyer, waits for a person.</p>
</div>

<section class="verdict" aria-labelledby="v-h">
 <div class="vhead"><h2 id="v-h">Published IDs, checked two ways</h2>
 <div class="segs"><div class="seg" role="radiogroup" aria-label="Which list" id="cseg">{''.join(f'<button type="button" role="radio" aria-checked="{str(i == len(ORDER) - 1).lower()}" data-c="{e(c)}">{e(LABEL[c])}&nbsp; <span>{len(S[c]["records"])}</span></button>' for i, c in enumerate(ORDER))}</div>
 <div class="seg" role="radiogroup" aria-label="How IDs are checked" id="mseg">
  <button type="button" role="radio" aria-checked="false" data-m="fmt">Format only</button>
  <button type="button" role="radio" aria-checked="true" data-m="desk">Authority check</button>
 </div></div></div>
 <p class="cnote" id="cnote"></p>
 <div class="sumbar" id="sum"></div>
 <div class="board" id="board" role="list"></div>
 <div class="detail" id="detail" aria-live="polite"></div>
 <div class="legend"><span><i class="ok"></i>Business: reverse charge</span><span><i class="bad"></i>Not confirmed: charge VAT</span><span><i class="wait"></i>Authority did not answer</span><span><i class="chg"></i>Tax would change</span><span>Select a tile to see the evidence.</span></div>
</section>

<div class="layout"><div class="content">
<h2 id="why">Why it matters</h2>
<p class="point">A format check only says an ID has the right number of digits. Reverse charge is a claim that the buyer is a VAT-registered business today, and if that is wrong the seller owes the VAT it never charged. This desk asks the authority, keeps the dated answer (VIES gives a consultation number only when the seller's own VAT ID is sent with the request), and only acts on its own when nothing about the tax changes.</p>

<h2 id="queue">Review queue</h2>
<p class="note">{len(review)} of {len(ALL)} need a person: the tax on invoices already sent would change, the name differs, or the company now publishes a different ID. Approving one applies the status and the invoice wording shown.</p>
{queue_html}

<h2 id="funnel">From a list of companies to confirmed IDs</h2>
<div class="chart">{funnel_svg}</div>
<p class="note">Claude read each legal-notice page {runs} times through the Message Batches API (${cost} for every read in both lists) and a page counted only when all {runs} reads named the same ID and code found that ID, character for character, on the page.</p>

<h2 id="rules">What it does on its own</h2>
<div class="rule2"><div><h3>Acts on its own</h3><ul><li>The authority confirms and the tax result stays the same: set Verified, store the dated answer.</li><li>The authority is down: keep the current status, check again later.</li></ul></div>
<div><h3>Sends to review</h3><ul><li>Any change to the tax on invoices already sent.</li><li>A registry name that does not match the company on the page.</li><li>An old ID that is no longer the one the company publishes.</li><li>A Norwegian business outside the VAT register, being wound up, or a sub-unit (still a business, so no VOEC VAT, but a person confirms the entity).</li></ul></div></div>

<h2 id="country">By country</h2>
<div class="scroll"><table class="t"><thead><tr><th>Country</th><th>Companies</th><th>IDs checked</th><th>Confirmed</th><th>Not confirmed</th><th>To review</th></tr></thead><tbody>{''.join(per_country)}</tbody></table></div>

<h2 id="all">Every ID</h2>
<div class="seg" role="radiogroup" aria-label="Filter by action" id="flt">
 <button type="button" role="radio" aria-checked="true" data-t="all">All&nbsp; <span>{len(ALL)}</span></button>
 <button type="button" role="radio" aria-checked="false" data-t="Review">Review&nbsp; <span>{len(review)}</span></button>
 <button type="button" role="radio" aria-checked="false" data-t="Retry">Retry&nbsp; <span>{len(retry)}</span></button>
 <button type="button" role="radio" aria-checked="false" data-t="Auto">Auto&nbsp; <span>{len(auto)}</span></button>
</div>
<details class="all"><summary>Show the table of all {len(ALL)} IDs</summary>
<div class="scroll"><table class="t" id="rows"><thead><tr><th>Company</th><th>As printed</th><th>Format check</th><th>Authority check</th><th>Action</th></tr></thead><tbody>{''.join(rows)}</tbody></table></div></details>
</div>

<aside class="side" aria-label="About this build">
 <nav aria-label="On this page"><a href="#why">Why it matters</a><a href="#queue">Review queue</a><a href="#funnel">From list to confirmed IDs</a><a href="#rules">What it does on its own</a><a href="#country">By country</a><a href="#all">Every ID</a></nav>
 <div><h3>Data</h3><p>The IDs are real and public: German and Austrian companies must print their VAT ID in their Impressum, and Norwegian companies print their organisation number. They were read from each company's own site and checked live with VIES (European Commission) and the Brønnøysund Register Centre on {e(checked_day)}. None of these companies is a customer of anyone here; the seller and its invoices are hypothetical.</p></div>
 <div><h3>Run it yourself</h3><p>Python 3.13. The live checks need no key; reading pages needs an Anthropic API key.</p><pre>pip install -r requirements.txt
python -m tid.collect
python -m tid.extract --runs 3
python -m tid.verify
python -m tid.decide</pre></div>
 <div><a class="pill" href="https://github.com/pg2342-hub/tax-id-desk">Code on GitHub</a></div>
</aside></div>
</main>
<script>
const ALL={json.dumps([tile_data(r) for r in ALL], ensure_ascii=False)};
const NOTE={json.dumps({c: (f"IDs printed on {S[c]['funnel']['page_with_id']} of {S[c]['funnel']['companies']} companies' legal notices today." if c == "today" else f"IDs printed on {S[c]['funnel']['page_with_id']} of {S[c]['funnel']['companies']} companies' legal notices as the Internet Archive saved them between 2018 and 2020, the way a customer list holds IDs collected at signup years ago. Every one is checked against the authority today.") for c in ORDER}, ensure_ascii=False)};
let cohort={json.dumps(ORDER[-1])},R=[];
const C={{DE:"Germany",AT:"Austria",NO:"Norway"}};
let mode="desk",sel=null;
const esc=s=>String(s??"").replace(/[&<>"]/g,c=>({{"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}}[c]));
function cls(r){{if(mode==="fmt")return r.format_reverse_charge?"ok":"bad";
 if(r.authority_status==="UNAVAILABLE")return "wait";return r.reverse_charge?"ok":"bad";}}
function render(){{
 R=ALL.filter(r=>r.cohort===cohort);document.getElementById("cnote").textContent=NOTE[cohort];
 const n=k=>R.filter(r=>cls(r)===k).length;
 const chg=R.filter(r=>r.tax_changes).length, rev=R.filter(r=>r.action==="Review").length;
 document.getElementById("sum").innerHTML = mode==="fmt"
  ? `<div><b>${{n("ok")}}</b><span>marked Valid, reverse charge applied</span></div><div><b>${{n("bad")}}</b><span>rejected for shape</span></div><div><b>0</b><span>asked the tax authority</span></div><div><b>0</b><span>dated proof kept</span></div>`
  : `<div><b>${{n("ok")}}</b><span>confirmed today, reverse charge applies</span></div><div><b>${{n("bad")}}</b><span>not confirmed, charge VAT</span></div><div><b>${{chg}}</b><span>tax would change on invoices already sent</span></div><div><b>${{rev}}</b><span>sent to a person to review</span></div>`;
 document.getElementById("board").innerHTML=R.map((r,i)=>`<button class="tile ${{cls(r)}}${{mode==="desk"&&r.tax_changes?" chg":""}}${{sel===i?" sel":""}}" role="listitem" data-i="${{i}}" aria-label="${{esc(r.company)}}"><b>${{esc(r.company)}}</b><span>${{esc(r.normalized)}}</span></button>`).join("");
 document.querySelectorAll(".tile").forEach(t=>t.addEventListener("click",()=>{{sel=+t.dataset.i;render();}}));
 const r=R[sel??R.findIndex(x=>x.action==="Review")] || R[0];
 if(!r){{document.getElementById("detail").innerHTML="";return;}}
 const row=(k,v)=>`<dt>${{k}}</dt><dd>${{v}}</dd>`;
 document.getElementById("detail").innerHTML=`<h3>${{esc(r.company)}} <span class="n">${{C[r.country]}}</span></h3><dl>`+
  row("As printed",`<span class="n">${{esc(r.label||"")}} ${{esc(r.as_printed)}}</span>`+(r.archived_at?` <span class="ch">(archived ${{r.archived_at.slice(0,4)}}-${{r.archived_at.slice(4,6)}}-${{r.archived_at.slice(6,8)}})</span>`:""))+
  (r.cohort!=="today"?row("Published today",esc(r.published_today||"not found on today's page")):"")+
  row("Format check",`${{esc(r.format_status)}}${{r.checksum_ok?"":" (check digit fails)"}}`)+
  row("Authority",`${{esc(r.authority)}}: ${{esc(r.authority_status)}}${{r.user_error?" ("+esc(r.user_error)+")":""}}, ${{esc(r.proof)}}`)+
  row("Name on page",esc(r.legal_name||"not found"))+row("Name in registry",esc(r.registry_name||"not returned")+` (${{esc(r.name_check)}})`)+
  row("Decision",`${{esc(r.desk_status)}}; ${{r.reverse_charge?"reverse charge":"charge VAT"}}; action ${{esc(r.action)}}`)+
  (r.reasons&&r.reasons.length?row("Why",esc(r.reasons.join(" "))):"")+
  row("Invoice says",esc(r.invoice_note))+`</dl>`;
}}
document.querySelectorAll("#mseg button").forEach(b=>b.addEventListener("click",()=>{{
 document.querySelectorAll("#mseg button").forEach(x=>x.setAttribute("aria-checked",String(x===b)));mode=b.dataset.m;render();}}));
document.querySelectorAll("#cseg button").forEach(b=>b.addEventListener("click",()=>{{
 document.querySelectorAll("#cseg button").forEach(x=>x.setAttribute("aria-checked",String(x===b)));cohort=b.dataset.c;sel=null;render();}}));
document.querySelectorAll("#flt button").forEach(b=>b.addEventListener("click",()=>{{
 document.querySelectorAll("#flt button").forEach(x=>x.setAttribute("aria-checked",String(x===b)));
 const t=b.dataset.t;document.querySelectorAll("#rows tbody tr").forEach(r=>r.hidden=!(t==="all"||r.dataset.a===t));}}));
render();
</script></body></html>
"""
(ROOT / "docs").mkdir(exist_ok=True)
(ROOT / "docs/index.html").write_text(page, encoding="utf-8")
(ROOT / "docs/.nojekyll").write_text("", encoding="utf-8")
print("wrote docs/index.html", len(ALL), "records")
