#!/usr/bin/env bash
# Lighthouse lab report (REPORT ONLY, non-blocking) against the analytics-disabled PREVIEW build.
# Never run Lighthouse against site/ directly or production: site/ contains the production GA tag.
# Usage: tools/qa/lighthouse_report.sh <preview_base_url> <out_dir>
set -euo pipefail
BASE="${1:-http://127.0.0.1:8898}"; OUT="${2:-qa-out/public/lighthouse}"; mkdir -p "$OUT"; OUT="$(cd "$OUT" && pwd)"
QA="$(cd "$(dirname "$0")" && pwd)"
export CHROME_PATH="$(cd "$QA" && node -e "console.log(require('playwright').chromium.executablePath())")"
cd "$QA/lighthouse"
for p in / /en/ /orientacion /guanacaste-inversion-boutique/; do
  name=$(echo "$p" | sed 's#/#_#g'); [ "$name" = "_" ] && name="_home"
  for ff in mobile desktop; do
    extra=(); [ "$ff" = desktop ] && extra=(--preset=desktop)
    npx --no-install lighthouse "$BASE$p" "${extra[@]}" --quiet --output=json --output-path="$OUT/${ff}${name}.json" \
      --only-categories=performance,accessibility,best-practices,seo \
      --blocked-url-patterns='*googletagmanager.com*' --blocked-url-patterns='*google-analytics.com*' \
      --chrome-flags="--headless=new --no-sandbox" || echo "lighthouse failed for $p ($ff)"
  done
done
# Keep only scores and key metrics: Lighthouse JSON embeds page screenshots (data:image), which are not
# approved artifacts. Full reports are deleted after summarising.
node -e '
const fs=require("fs"),d=process.argv[1];const rows=[];
for(const f of fs.readdirSync(d).filter(f=>f.endsWith(".json")&&!f.endsWith(".summary.json"))){const j=JSON.parse(fs.readFileSync(d+"/"+f));const c=j.categories||{};const a=j.audits||{};
const s={page:f.replace(".json",""),lighthouse:j.lighthouseVersion,scores:{},metrics:{}};
for(const k of ["performance","accessibility","best-practices","seo"])s.scores[k]=c[k]?Math.round(c[k].score*100):null;
for(const k of ["first-contentful-paint","largest-contentful-paint","total-blocking-time","cumulative-layout-shift","speed-index","total-byte-weight"])s.metrics[k]=a[k]?a[k].numericValue:null;
s.failing_accessibility=Object.values(a).filter(x=>x&&x.score===0&&(c.accessibility&&c.accessibility.auditRefs||[]).some(r=>r.id===x.id)).map(x=>x.id);
fs.writeFileSync(d+"/"+f.replace(".json",".summary.json"),JSON.stringify(s,null,1));fs.unlinkSync(d+"/"+f);
rows.push([s.page,...Object.values(s.scores),Math.round(s.metrics["largest-contentful-paint"]||0),s.metrics["total-byte-weight"]])}
console.log("page | perf | a11y | best | seo | LCP ms (lab) | bytes");rows.forEach(r=>console.log(r.join(" | ")));' "$OUT" | tee "$OUT/summary.txt"
