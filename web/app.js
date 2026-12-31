"use strict";
const $ = (id) => document.getElementById(id);
const state = {
  lang: "zh",
  scope: "trials",
  tab: "brief",
  inputs: {},
  history: [],
  counter: 0,
};
const t = (zh, en) => (state.lang === "zh" ? zh : en);
const fmt = (x) =>
  x == null ? "—" : x.toLocaleString("en-US", { maximumFractionDigits: 2 });
const pct = (x) => (x == null ? "—" : fmt(100 * x) + "%");
const signed = (x) => (x == null ? "—" : (x > 0 ? "+" : "") + fmt(x));
const esc = (x) =>
  String(x ?? "—").replace(
    /[&<>"']/g,
    (ch) =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[
        ch
      ],
  );
const templates = {
  trials: "trials.csv",
  funnel: "funnel.csv",
  document: "quarterly.evidence.json",
};
const icons = {
  trials: "M3 19V6M3 19H21M7 14L12 9L15 12L21 5M17 5H21V9",
  funnel: "M3 5H21L14 13V19L10 21V13ZM8 10H16",
  document: "M6 2H15L20 7V22H6ZM15 2V8H20M10 12H16M10 16H14",
};
const names = () => ({
  trials: [
    t("版本决策", "Rollout review"),
    t("试用转付费", "Trial to paid"),
    t("新版发布复盘", "Release investigation"),
  ],
  funnel: [
    t("转化分析", "Funnel audit"),
    t("客群构成与表现", "Mix and rates"),
    t("转化率变化归因", "Conversion breakdown"),
  ],
  document: [
    t("报表溯源", "Report lookup"),
    t("金额、单位与出处", "Units and citations"),
    t("报表数字核验", "Document evidence"),
  ],
});
const templateLink = (name) =>
  '<a href="/examples/' + name + '" download>' + esc(name) + " ↓</a>";
function hints() {
  return {
    trials: [
      t("回滚判断", "Rollback"),
      t("渠道与人群", "Cohorts"),
      t("失败与退款", "Quality signals"),
      t("能确定原因吗？", "Causality"),
    ],
    funnel: [
      t("拆分变化", "Breakdown"),
      t("两组都进步了吗？", "Both up?"),
      t("恢复原占比", "What if?"),
      t("是营销活动导致的吗？", "Campaign effect?"),
    ],
    document: [
      t("金额换算", "Units"),
      t("作者如何解释？", "Author claim"),
      t("三季度订单", "Q3 orders"),
      t("能解释转化率吗？", "Source boundaries"),
    ],
  }[state.scope];
}
function question(i = 0) {
  return state.config.prompts[state.scope][i][state.lang === "zh" ? 0 : 1];
}
function labelUI() {
  document.documentElement.lang = t("zh-CN", "en");
  document.querySelectorAll("[data-en]").forEach((el) => {
    if (!el.dataset.zh) el.dataset.zh = el.textContent;
    el.textContent = t(el.dataset.zh, el.dataset.en);
  });
  $("lang").textContent = t("English", "中文");
  $("mode").textContent = state.config.model
    ? t("本机 Ollama 已配置", "Local Ollama configured")
    : t("本机计算", "Local computation");
  $("cases").innerHTML = Object.entries(names())
    .map(
      ([id, [title, desc]]) =>
        '<button data-case="' +
        id +
        '" class="' +
        (id === state.scope ? "active" : "") +
        '" aria-pressed="' +
        (id === state.scope) +
        '">' +
        '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="' +
        icons[id] +
        '"/></svg><span>' +
        title +
        "<small>" +
        desc +
        "</small></span></button>",
    )
    .join("");
  const file = state.inputs[state.scope],
    name = templates[state.scope];
  $("current").textContent = names()[state.scope][2];
  $("label").textContent = file
    ? t("本地数据", "Local input")
    : t("模拟样例", "Synthetic example");
  $("filename").innerHTML = file
    ? esc(file.name)
    : esc(name) +
      '<a href="/examples/' +
      name +
      '" download>' +
      t("下载样例", "Download sample") +
      " ↓</a>";
  $("restore").hidden = !file;
  $("quick").innerHTML = hints()
    .map(
      (x, i) =>
        '<button data-prompt="' +
        i +
        '" title="' +
        esc(question(i)) +
        '">↗ ' +
        x +
        "</button>",
    )
    .join("");
  $("query").placeholder = t("用中文或英语提问", "Ask in English or Chinese");
  recent();
}
function recent() {
  $("history").innerHTML = state.history
    .map(
      (x, i) =>
        '<button data-hist="' +
        i +
        '" title="' +
        esc(x.q) +
        '">' +
        esc(x.q) +
        "</button>",
    )
    .join("");
  $("clear").hidden = !state.history.length;
}
async function request(url, data) {
  const resp = await fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(data),
  });
  if (!resp.ok) throw Error((await resp.json()).error || resp.statusText);
  return resp;
}
function notice(message = "") {
  $("notice").hidden = !message;
  $("notice").textContent = message;
}
async function run(q, params = state.inputs[state.scope], importing = false) {
  const job = ++state.counter;
  const payload = {
    case: state.scope,
    lang: state.lang,
    question: q,
    ...(params?.data || {}),
  };
  if (!importing) $("query").value = q;
  $("output").hidden = true;
  $("download").disabled = true;
  notice(t("正在复核数据…", "Checking data…"));
  try {
    const result = await (await request("/api/ask", payload)).json();
    if (job !== state.counter) return;
    if (importing) {
      $("query").value = q;
      state.inputs[state.scope] = params;
      state.history = state.history.filter(
        (item) => item.scope !== state.scope,
      );
      $("importer").close();
      labelUI();
    }
    state.data = result;
    state.payload = payload;
    state.tab = "brief";
    state.history = [
      { q, scope: state.scope },
      ...state.history.filter((x) => x.q !== q || x.scope !== state.scope),
    ].slice(0, 7);
    notice();
    recent();
    render();
    $("output").hidden = false;
    $("download").disabled = false;
  } catch (err) {
    if (job !== state.counter) return;
    if (importing) {
      $("import-error").textContent = err.message;
      notice();
      $("output").hidden = !state.data;
      $("download").disabled = !state.data;
    } else notice(err.message);
  }
}
function switchCase(id, q) {
  state.scope = id;
  state.data = null;
  state.payload = null;
  labelUI();
  run(q || question());
}
const head = (title, side = "") =>
  '<div class="head"><h2>' +
  esc(title) +
  "</h2><span>" +
  esc(side) +
  "</span></div>";
const panel = (body) => '<section class="panel">' + body + "</section>";
function table(headers, rows, selected = -1) {
  return (
    '<div class="scroll" tabindex="0"><table><thead><tr>' +
    headers.map((h) => '<th scope="col">' + esc(h) + "</th>").join("") +
    "</tr></thead><tbody>" +
    rows
      .map(
        (row, i) =>
          "<tr" +
          (selected === i ? ' class="highlight"' : "") +
          ">" +
          row
            .map(
              (v) =>
                "<td" +
                (String(v).length > 38 ? ' class="wraptext"' : "") +
                ">" +
                esc(v) +
                "</td>",
            )
            .join("") +
          "</tr>",
      )
      .join("") +
    "</tbody></table></div>"
  );
}
const groupLabel = (s) =>
  s.channel +
  " · " +
  (s.prior_free ? t("用过免费版", "Prior user") : t("未使用", "First use"));
function trialEvidence(d) {
  return (
    panel(
      head(t("按版本核对", "By release"), "UTC · " + d.as_of) +
        table(
          [
            t("版本", "Version"),
            t("付费 / 账号", "Paid / trials"),
            t("付费率", "Paid rate"),
            t("失败 / 使用", "Failed / uses"),
            t("每百次失败", "Per 100"),
            t("退款 / 付费", "Refunds / paid"),
            t("退款率", "Refund rate"),
          ],
          d.versions.map((r) => [
            r.version,
            r.payers + " / " + r.accounts,
            pct(r.rate),
            r.failures + " / " + r.uses,
            fmt(r.failures_per_100),
            r.refunded_payers + " / " + r.payers,
            pct(r.refund_rate),
          ]),
        ),
    ) +
    panel(
      head(
        t("首次试用分组", "First-trial strata"),
        t("按版本名升序比较", "Version names sorted ascending"),
      ) +
        table(
          [
            t("渠道 · 试用前经历", "Channel · prior usage"),
            t("版本", "Version"),
            t("账号", "Trials"),
            t("付费", "Paid"),
            t("付费率", "Rate"),
            t("失败", "Failures"),
            t("退款", "Refunds"),
          ],
          d.strata.map((s) => [
            groupLabel(s),
            s.version,
            s.accounts,
            s.payers,
            pct(s.rate),
            s.failures,
            s.refunded_payers,
          ]),
        ),
    ) +
    panel(
      head(
        t("原始事件编号", "Source events"),
        t("每组一个示例账号", "One witness per cell"),
      ) +
        table(
          [
            t("渠道 · 试用前经历", "Channel · prior usage"),
            t("版本", "Release"),
            t("试用", "Trial"),
            t("免费使用", "Prior use"),
            t("付费", "Paid"),
            t("失败", "Failure"),
            t("退款", "Refund"),
          ],
          d.evidence.map((s) => [
            groupLabel(s),
            s.version,
            s.trial_id,
            s.prior_free_id,
            s.first_purchase_id,
            s.failed_use_id,
            s.refund_id,
          ]),
        ),
    )
  );
}
function funnelEvidence(d) {
  const ss = d.segments;
  return (
    panel(
      head(
        t("分组对照", "Segment comparison"),
        t("转化人数 / 访客数", "Conversions / visitors"),
      ) +
        table(
          [
            t("客群", "Group"),
            d.periods.baseline.label,
            d.periods.comparison.label,
            t("转化率", "Rates"),
            t("客群占比", "Mix"),
            t("贡献", "Contribution"),
          ],
          ss.map((s) => [
            s.segment,
            s.base_conversions + " / " + s.base_visitors,
            s.comp_conversions + " / " + s.comp_visitors,
            pct(s.base_rate) + " → " + pct(s.comp_rate),
            pct(s.base_weight) + " → " + pct(s.comp_weight),
            signed(s.change_pp) + " pp",
          ]),
        ),
    ) +
    panel(
      head(t("来源行编号", "Source row IDs")) +
        table(
          [
            t("客群", "Group"),
            d.periods.baseline.label,
            d.periods.comparison.label,
          ],
          ss.map((s) => [
            s.segment,
            s.base_ids.join(", ") || "—",
            s.comp_ids.join(", ") || "—",
          ]),
        ),
    )
  );
}
function docEvidence(d, r) {
  const fields = [
    t("指标", "Metric"),
    t("期间", "Period"),
    t("表头", "Header"),
    t("原值", "Raw"),
    t("标准值", "Value"),
    t("页", "Page"),
    "ID",
  ];
  return (
    panel(
      head(
        d.filename,
        d.source_verified
          ? t("PDF 指纹匹配", "Source digest matched")
          : t("仅验证导出文件，未附 PDF", "Export only · PDF not supplied"),
      ) +
        table(
          fields,
          d.facts.map((f) => [
            f.metric,
            f.period,
            f.header,
            f.raw,
            numUnit(f),
            f.page,
            f.source_id,
          ]),
          d.facts.findIndex((f) => f.id === r.selected),
        ),
    ) +
    d.claims
      .map((c) =>
        panel(
          head(t("作者原文", "Author statement"), c.id + " · p. " + c.page) +
            "<p>" +
            esc(c.quote) +
            "</p><span class='small'>" +
            esc(c.source_ids.join(" · ")) +
            "</span>",
        ),
      )
      .join("") +
    d.warnings.map((w) => panel(esc(w))).join("")
  );
}
function numUnit(f) {
  return fmt(f.value) + " " + f.unit;
}
function evidence(r) {
  if (!r.sources.length) return panel(esc(r.answer));
  const d = r.data;
  let body =
    r.case === "trials"
      ? trialEvidence(d)
      : r.case === "funnel"
        ? funnelEvidence(d)
        : docEvidence(d, r);
  if (d.checks)
    body += panel(
      head(t("数据检查", "Data checks")) +
        table(
          [t("检查项", "Check"), t("结果", "Result")],
          Object.entries(d.checks),
        ),
    );
  return (
    body +
    panel(
      head(t("输入文件", "Source files"), "SHA-256") +
        r.sources
          .map(
            (src) =>
              "<h3>" +
              esc(src.name) +
              " · " +
              fmt(src.bytes) +
              ' B</h3><code class="digest">' +
              esc(src.sha256) +
              "</code>",
          )
          .join("") +
        (r.demo
          ? '<div class="pair">' +
            (r.case === "document"
              ? templateLink("quarterly.evidence.json") +
                templateLink("quarterly-brief.pdf")
              : r.case === "funnel"
                ? templateLink("funnel.csv") +
                  templateLink("funnel.evidence.json")
                : templateLink("trials.csv")) +
            "</div>"
          : ""),
    )
  );
}
function chart(r) {
  const d = r.data;
  if (r.case === "document") {
    const point = d.facts.find((f) => f.id === r.selected);
    const points = d.facts.filter(
      (f) => !point || f.chart_id === point.chart_id,
    );
    if (!point)
      return (
        "<p>" +
        t("展开证据明细查看各个指标。", "See evidence for individual series.") +
        "</p>"
      );
    const max = Math.max(1, ...points.map((x) => Math.abs(x.value)));
    return (
      '<h3 style="margin-top:17px">' +
      esc(point.header) +
      "</h3>" +
      points
        .map(
          (f) =>
            '<div class="pair"><span>' +
            esc(f.period) +
            "</span><b>" +
            esc(numUnit(f)) +
            '</b></div><div class="bar"><i style="width:' +
            (Math.abs(f.value) * 100) / max +
            "%;background:" +
            (f.id === point.id ? "#075a4e" : "#9bbfb2") +
            '"></i></div>',
        )
        .join("") +
      '<div class="small">' +
      t("柱长按绝对值显示", "Length shows magnitude") +
      "</div>"
    );
  }
  const c = d.comparison;
  if (r.case === "trials" && !c?.comparable)
    return (
      '<p style="margin-top:20px">' +
      t(
        "分层样本不足，不展示贡献拆分。",
        "No supported breakdown for these strata.",
      ) +
      "</p>"
    );
  const a = r.case === "trials" ? d.versions[0].rate : d.periods.baseline.rate;
  const b =
    r.case === "trials" ? d.versions[1].rate : d.periods.comparison.rate;
  const within =
    r.case === "trials" ? c.standardized_delta_pp : d.effects.within_pp;
  const mix = r.case === "trials" ? c.mix_pp : d.effects.mix_pp;
  const bars = [
    [0, a * 100, pct(a), t("基准", "Before")],
    [a * 100, a * 100 + within, signed(within), t("组内", "Within")],
    [a * 100 + within, a * 100 + within + mix, signed(mix), t("构成", "Mix")],
  ];
  if (d.effects?.entry_exit_pp)
    bars.push([
      bars.at(-1)[1],
      100 * b,
      signed(d.effects.entry_exit_pp),
      t("进出", "Entry / exit"),
    ]);
  bars.push([0, b * 100, pct(b), t("比较", "After")]);
  const values = bars.flatMap((x) => x.slice(0, 2));
  const lo = Math.min(...values),
    hi = Math.max(1, ...values);
  const y = (value) => 172 - ((value - lo) / (hi - lo)) * 126;
  const col = 462 / bars.length,
    w = col * 0.62;
  let svg =
    '<svg class="bridge" role="img" aria-label="' +
    t("转化率贡献瀑布图", "Conversion bridge") +
    '" viewBox="0 0 470 213">' +
    '<path stroke="#d2dad6" d="M5 ' +
    y(0) +
    'h460"/>';
  bars.forEach(([start, end, value, name], i) => {
    const x = 4 + col * (i + 0.5);
    const outer = i === 0 || i === bars.length - 1;
    const color = outer ? "#134e45" : end >= start ? "#3ca688" : "#d77850";
    const top = y(Math.max(start, end)),
      bottom = y(Math.min(start, end));
    if (i < bars.length - 1)
      svg +=
        '<path stroke="#83958e" stroke-dasharray="4 3" d="M' +
        (x + w / 2) +
        " " +
        y(end) +
        "h" +
        (col - w) +
        '"/>';
    svg +=
      '<rect x="' +
      (x - w / 2) +
      '" y="' +
      top +
      '" width="' +
      w +
      '" height="' +
      Math.max(1, bottom - top) +
      '" rx="4" fill="' +
      color +
      '"/>' +
      '<text class="bold" x="' +
      x +
      '" y="' +
      (top - 9) +
      '">' +
      esc(value) +
      '</text><text class="tick" x="' +
      x +
      '" y="201">' +
      name +
      "</text>";
  });
  return (
    svg +
    '</svg><p class="hint">' +
    t(
      "中间各项使用百分点，按两期平均权重拆分。",
      "Middle bars use percentage points at midpoint weights.",
    ) +
    "</p>"
  );
}
function brief(r) {
  let status = {
    observed: t("已核算", "Calculated"),
    insufficient: t("证据不足", "Insufficient evidence"),
    scenario: t("假设情景", "What if"),
    review: t("需要复核", "Review needed"),
  }[r.status];
  let html =
    '<span class="tag ' +
    r.status +
    '">' +
    status +
    "</span><h1>" +
    esc(r.title) +
    '</h1><p class="answer">' +
    esc(r.answer) +
    "</p>";
  if (r.metrics.length) {
    const stats = r.metrics
      .map(
        (m) =>
          '<div class="stat"><label>' +
          esc(m.label) +
          "</label><b>" +
          esc(m.value).replace(/ (个百分点|pp)$/, " <small>$1</small>") +
          "</b><span>" +
          esc(m.note) +
          "</span></div>",
      )
      .join("");
    const title =
      r.case === "document"
        ? t("数值核验", "Source check")
        : t("转化率拆分", "Conversion bridge");
    const detail = r.findings.map(
      (f) =>
        '<div class="finding"><h3>' +
        esc(f.title) +
        "</h3><p>" +
        esc(f.text) +
        '</p><button class="cite" data-tab="sources">↗ ' +
        esc(f.cite) +
        "</button></div>",
    );
    const card = panel(
      head(
        title,
        r.case === "trials" ? t("首次试用 · 七天", "7-day window") : "",
      ) +
        '<div class="stats">' +
        stats +
        "</div>" +
        chart(r),
    );
    html += detail.length
      ? '<div class="grid">' +
        card +
        panel(detail.slice(0, 2).join("")) +
        "</div>"
      : card;
    if (detail.length > 2)
      html += panel(
        head(t("进一步排查", "Follow-up checks")) + detail.slice(2).join(""),
      );
  } else if (r.findings.length)
    html += panel(r.findings.map((f) => "<p>" + esc(f.text) + "</p>").join(""));
  if (
    r.case === "funnel" &&
    r.data.segments?.length === 2 &&
    r.data.segments.every((s) => s.comp_rate != null)
  ) {
    const a = r.data.segments[0],
      b = r.data.segments[1];
    html += panel(
      head(
        t("客群占比实验", "Traffic mix experiment"),
        t("固定后期各组转化率", "Fixed later rates"),
      ) +
        '<label class="pair" for="share"><span>' +
        esc(b.segment) +
        ' <b id="portion"></b></span><strong id="projected"></strong></label>' +
        '<input class="ruler" id="share" type="range" min="0" max="100" step="any" value="' +
        (r.scenario?.shares?.[b.segment] ?? b.comp_weight) * 100 +
        '"><p class="small">' +
        esc(a.segment) +
        " " +
        pct(a.comp_rate) +
        " · " +
        esc(b.segment) +
        " " +
        pct(b.comp_rate) +
        "<br>" +
        t(
          "拖动可预览其他占比，导出报告保留提问时的结果。",
          "Drag to explore. Exports keep the submitted result.",
        ) +
        "</p>",
    );
  }
  if (r.next.length)
    html +=
      '<section class="next"><h2>' +
      t("下一步", "Next checks") +
      "</h2>" +
      r.next.map((s) => "<p>" + esc(s) + "</p>").join("") +
      "</section>";
  return html;
}
function render() {
  const r = state.data;
  document
    .querySelectorAll("#tabs [data-tab]")
    .forEach((b) =>
      b.setAttribute("aria-pressed", String(b.dataset.tab === state.tab)),
    );
  $("result").innerHTML =
    state.tab === "brief"
      ? brief(r)
      : state.tab === "sources"
        ? evidence(r)
        : panel(
            head(t("执行记录", "Investigation log"), r.planner) +
              r.trace
                .map(
                  (x, i) =>
                    '<div class="stage"><span>' +
                    String(i + 1).padStart(2, "0") +
                    "</span><div><code>" +
                    esc(x.tool) +
                    "</code><p>" +
                    esc(x.note) +
                    "</p></div></div>",
                )
                .join(""),
          );
  if ($("share")) {
    const slider = $("share");
    const [a, b] = r.data.segments;
    slider.oninput = () => {
      const w = slider.value / 100;
      $("portion").textContent = pct(w);
      $("projected").textContent =
        t("假设转化率 ", "Scenario ") +
        pct(w * b.comp_rate + (1 - w) * a.comp_rate);
    };
    slider.oninput();
  }
}
function showImport() {
  const k = state.scope;
  $("import-error").textContent = "";
  $("instructions").textContent = {
    trials: t(
      "上传事件明细，填写 UTC 截止时间。版本名按字典序比较。",
      "Use event-level records and a UTC cutoff. Versions are ordered lexically.",
    ),
    funnel: t(
      "上传两期客群计数。可以附上同一 CSV 生成的 Funnel Audit 证据。",
      "Use segment counts. Optionally verify a matching Funnel Audit export.",
    ),
    document: t(
      "选择 PDF Atlas 导出的 evidence.json。浏览器不会直接解析 PDF。",
      "Select a PDF Atlas evidence.json export. Raw PDFs require the upstream parser.",
    ),
  }[k];
  $("inputs").innerHTML =
    "<label>" +
    t("本地文件", "Local file") +
    '<input type="file" id="inputfile" required accept="' +
    (k === "document" ? ".json" : ".csv") +
    '"></label>' +
    (k === "trials"
      ? "<label>UTC · " +
        t("截止时间（不含）", "Exclusive cutoff") +
        '<input id="cutoff" required placeholder="' +
        esc(state.config.cutoff) +
        '"></label>'
      : k === "funnel"
        ? '<div class="fields"><label>' +
          t("基准期", "Baseline") +
          '<input required id="before" value="before"></label><label>' +
          t("比较期", "Comparison") +
          '<input required id="after" value="after"></label></div><label>Funnel Audit · ' +
          t("选填", "optional") +
          '<input type="file" id="audit" accept=".json"></label>'
        : "") +
    templateLink(templates[k]);
  $("importer").showModal();
}
async function readFile(file) {
  if (file.size > 4000000) throw Error(t("超过 4 MB", "File exceeds 4 MB"));
  return new TextDecoder("utf-8", { fatal: true, ignoreBOM: true }).decode(
    await file.arrayBuffer(),
  );
}
$("import-form").onsubmit = async (e) => {
  e.preventDefault();
  const go = e.target.querySelector('[type="submit"]');
  go.disabled = true;
  try {
    const file = $("inputfile").files[0],
      data = { text: await readFile(file) };
    if (state.scope === "trials") data.as_of = $("cutoff").value.trim();
    if (state.scope === "funnel") {
      data.baseline = $("before").value.trim();
      data.compare = $("after").value.trim();
      if ($("audit").files[0]) data.audit = await readFile($("audit").files[0]);
    }
    await run(
      state.scope === "document"
        ? t("报告中的数值有哪些？", "What values are in the report?")
        : question(),
      { name: file.name, data },
      true,
    );
  } catch (err) {
    $("import-error").textContent = err.message;
  } finally {
    go.disabled = false;
  }
};
function save(blob, name) {
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 3000);
}
$("download").onclick = async () => {
  const current = state.payload;
  try {
    const res = await request("/api/report", current);
    save(await res.blob(), "fieldwork-" + current.case + ".html");
  } catch (err) {
    notice(err.message);
  }
};
$("json").onclick = () =>
  save(
    new Blob([JSON.stringify(state.data, null, 2)], {
      type: "application/json",
    }),
    "fieldwork-" + state.scope + ".json",
  );
$("ask").onsubmit = (e) => {
  e.preventDefault();
  run($("query").value.trim());
};
$("load").onclick = showImport;
$("close").onclick = () => $("importer").close();
$("restore").onclick = () => {
  delete state.inputs[state.scope];
  state.history = state.history.filter((x) => x.scope !== state.scope);
  switchCase(state.scope);
};
$("clear").onclick = () => {
  state.history = [];
  recent();
};
$("lang").onclick = () => {
  const current = $("query").value;
  const i = state.config.prompts[state.scope].findIndex((pair) =>
    pair.includes(current),
  );
  state.lang = t("en", "zh");
  labelUI();
  run(i < 0 ? current : question(i));
};
document.addEventListener("click", (e) => {
  const b = e.target.closest("button");
  if (!b) return;
  if (b.dataset.case) switchCase(b.dataset.case);
  if (b.dataset.tab) {
    state.tab = b.dataset.tab;
    render();
  }
  if (b.dataset.prompt) run(question(Number(b.dataset.prompt)));
  if (b.dataset.hist) {
    const item = state.history[Number(b.dataset.hist)];
    switchCase(item.scope, item.q);
  }
});
fetch("/api/config")
  .then((r) => r.json())
  .then((config) => {
    state.config = config;
    if (location.hash === "#en") state.lang = "en";
    switchCase("trials");
  })
  .catch((e) => notice(e.message));
