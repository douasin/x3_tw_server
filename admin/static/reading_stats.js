// 閱讀統計的畫面，管理頁與讀者的書架頁共用。
// readingStatsElement(summary) 回傳一個可以放進頁面的元素；summary 是伺服器的閱讀時間摘要
// （admin/reader_views.py 的 reading_time_summary_of_reading_code）。
// 內容：五個數字；日曆熱度圖（一格一天，一欄一週）；一週裡的閱讀時段（一格一小時）；各本書的時數。
// 深淺只用一個色系由淺到深；格子的顏色不是唯一的資訊，游標移上去或點一下，圖的下方會寫出那一格的日期與時數。
"use strict";

(function () {
  // 沒有閱讀的格子，以及有閱讀時由少到多的四階
  const EMPTY_COLOUR = "#f0efec";
  const SHADES = ["#cde2fb", "#86b6ef", "#3987e5", "#104281"];
  // 日曆熱度圖：一天讀滿這幾分鐘各往上一階
  const DAY_STEP_MINUTES = [1, 20, 60, 120];
  const WEEKDAY_LABELS = ["一", "二", "三", "四", "五", "六", "日"];
  const STYLE_ID = "readingStatsStyle";
  const STYLE = `
    .readingStats { color: #222; font-size: 0.9rem; }
    .readingStats .numbers { display: flex; flex-wrap: wrap; gap: 0.5rem 1.4rem; margin: 0.4rem 0 0.8rem; }
    .readingStats .number .label { color: #666; font-size: 0.8rem; }
    .readingStats .number .value { font-size: 1.15rem; font-weight: 600; }
    .readingStats h3 { font-size: 0.9rem; margin: 1rem 0 0.4rem; color: #444; }
    .readingStats .scroll { overflow-x: auto; overflow-y: hidden; padding-bottom: 4px; }
    .readingStats .grid { display: grid; gap: 3px; width: max-content; }
    .readingStats .grid .cell { width: 13px; height: 13px; border-radius: 2px; }
    .readingStats .grid .axis { font-size: 0.68rem; color: #666; line-height: 13px; height: 13px; padding-right: 4px; white-space: nowrap; }
    .readingStats .detail { min-height: 1.3em; color: #444; font-size: 0.8rem; margin-top: 0.3rem; }
    .readingStats .key { display: flex; align-items: center; gap: 3px; font-size: 0.75rem; color: #666; margin-top: 0.2rem; }
    .readingStats .key .cell { width: 13px; height: 13px; border-radius: 2px; }
    .readingStats table { border-collapse: collapse; }
    .readingStats td { padding: 0.15rem 1rem 0.15rem 0; border: 0; }
    .readingStats td.time { text-align: right; white-space: nowrap; font-variant-numeric: tabular-nums; }
  `;

  function element(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
  }

  function durationText(seconds) {
    const minutes = Math.floor(seconds / 60);
    if (minutes >= 60) return Math.floor(minutes / 60) + " 小時 " + (minutes % 60) + " 分";
    return minutes >= 1 || seconds === 0 ? minutes + " 分" : "不到 1 分";
  }

  function colourOfLevel(level) {
    return level < 0 ? EMPTY_COLOUR : SHADES[level];
  }

  function levelOfDay(seconds) {
    let level = -1;
    for (const minutes of DAY_STEP_MINUTES) {
      if (seconds >= minutes * 60) level += 1;
    }
    return seconds > 0 ? Math.max(level, 0) : -1;
  }

  // 相對的階：以最大的那一格為準分成四等分
  function levelOfShare(seconds, largest) {
    return seconds > 0 ? Math.min(SHADES.length - 1, Math.floor(seconds * SHADES.length / (largest + 1))) : -1;
  }

  function cell(level, detailText, detail) {
    const node = element("div", "cell");
    node.style.background = colourOfLevel(level);
    const show = () => { detail.textContent = detailText; };
    node.addEventListener("pointerenter", show);
    node.addEventListener("click", show);
    return node;
  }

  function shadeKey() {
    const key = element("div", "key");
    key.append("少");
    for (let level = -1; level < SHADES.length; level += 1) {
      const node = element("div", "cell");
      node.style.background = colourOfLevel(level);
      key.append(node);
    }
    key.append("多");
    return key;
  }

  // 日曆：一欄一週、由上到下是星期一到日，最右一欄是本週；第一列上方標月份
  function calendar(days, detail) {
    const grid = element("div", "grid");
    const mondayIndexOf = dateText => (new Date(dateText + "T00:00:00Z").getUTCDay() + 6) % 7;
    const leadingBlanks = mondayIndexOf(days[0].date);
    const weekCount = Math.ceil((leadingBlanks + days.length) / 7);
    grid.style.gridTemplateColumns = "auto repeat(" + weekCount + ", 13px)";
    grid.style.gridTemplateRows = "repeat(8, 13px)";
    grid.style.gridAutoFlow = "column";
    grid.append(element("div", "axis", ""));
    WEEKDAY_LABELS.forEach((label, index) => grid.append(element("div", "axis", index % 2 === 0 ? label : "")));
    // 月份標在那個月開始的那一欄；最左邊那一欄不標（它的月份多半只剩幾天，會和下一個月的字疊在一起）
    let shownMonth = days[0].date.slice(5, 7);
    for (let week = 0; week < weekCount; week += 1) {
      const lastDay = days[Math.min(days.length - 1, week * 7 + 6 - leadingBlanks)];
      const month = lastDay.date.slice(5, 7);
      const label = element("div", "axis", month !== shownMonth ? String(Number(month)) + "月" : "");
      label.style.overflow = "visible";
      grid.append(label);
      shownMonth = month;
      for (let weekday = 0; weekday < 7; weekday += 1) {
        const day = days[week * 7 + weekday - leadingBlanks];
        if (!day) {
          grid.append(element("div"));
          continue;
        }
        grid.append(cell(levelOfDay(day.seconds), day.date + "（" + WEEKDAY_LABELS[weekday] + "）：" + durationText(day.seconds), detail));
      }
    }
    return grid;
  }

  // 時段：一列是一個星期幾，一欄是一個鐘點
  function weekdayHours(rows, detail) {
    const grid = element("div", "grid");
    grid.style.gridTemplateColumns = "auto repeat(24, 13px)";
    const largest = Math.max(...rows.map(row => Math.max(...row)));
    grid.append(element("div", "axis", ""));
    for (let hour = 0; hour < 24; hour += 1) grid.append(element("div", "axis", hour % 6 === 0 ? String(hour) : ""));
    rows.forEach((row, weekday) => {
      grid.append(element("div", "axis", WEEKDAY_LABELS[weekday]));
      row.forEach((seconds, hour) => grid.append(cell(
        levelOfShare(seconds, largest), "星期" + WEEKDAY_LABELS[weekday] + " " + hour + " 點：" + durationText(seconds), detail)));
    });
    return grid;
  }

  function books(list) {
    const table = element("table");
    for (const book of list) {
      const row = element("tr");
      row.append(element("td", "", book.title === null ? "其它書（不是書架上的書，或開始分書記錄之前讀的）" : book.title),
                 element("td", "time", durationText(book.seconds)));
      table.append(row);
    }
    return table;
  }

  // startAtEnd：圖比畫面寬時先捲到最右邊（日曆最新的一週在右邊）
  function section(title, chart, withKey, startAtEnd = false) {
    const detail = element("div", "detail");
    const scroll = element("div", "scroll");
    scroll.append(chart(detail));
    if (startAtEnd) requestAnimationFrame(() => { scroll.scrollLeft = scroll.scrollWidth; });
    const nodes = [element("h3", "", title), scroll];
    if (withKey) nodes.push(shadeKey(), detail);
    return nodes;
  }

  window.readingStatsElement = function (summary) {
    if (!document.getElementById(STYLE_ID)) {
      const style = element("style");
      style.id = STYLE_ID;
      style.textContent = STYLE;
      document.head.append(style);
    }
    const root = element("div", "readingStats");
    const numbers = element("div", "numbers");
    for (const [label, value] of [["今天", durationText(summary.todaySeconds)], ["本週", durationText(summary.weekSeconds)],
                                  ["本月", durationText(summary.monthSeconds)], ["累計", durationText(summary.totalSeconds)],
                                  ["連續閱讀", summary.daysInARow + " 天"]]) {
      const number = element("div", "number");
      number.append(element("div", "label", label), element("div", "value", value));
      numbers.append(number);
    }
    root.append(numbers);
    root.append(...section("近一年，一格一天", detail => calendar(summary.days, detail), true, true));
    root.append(...section("一週裡的閱讀時段，一格一小時（近一年合計）", detail => weekdayHours(summary.weekdayHours, detail), true));
    if (summary.books.length) root.append(...section("各本書", () => books(summary.books), false));
    return root;
  };
})();
