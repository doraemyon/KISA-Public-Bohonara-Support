"use strict";

const copyButton = document.getElementById("copy-all");
const noticeText = document.getElementById("notice-text");
const copyStatus = document.getElementById("copy-status");
const copyLabel = copyButton?.querySelector("span");
const copyCaption = copyLabel?.textContent || copyButton?.textContent;
let copyReset;

function getNoticeValue() {
  const lines = noticeText.querySelectorAll(".line-content");
  if (lines.length) {
    return Array.from(lines, (line) => line.textContent || "").join("\n");
  }
  return noticeText.textContent || "";
}

function legacyCopy(value) {
  const temporary = document.createElement("textarea");
  temporary.value = value;
  temporary.setAttribute("aria-hidden", "true");
  temporary.setAttribute("autocomplete", "off");
  temporary.style.position = "fixed";
  temporary.style.top = "0";
  temporary.style.left = "-9999px";
  temporary.style.width = "1px";
  temporary.style.height = "1px";
  temporary.style.opacity = "0";
  temporary.contentEditable = "true";
  temporary.readOnly = false;
  document.body.appendChild(temporary);

  try {
    temporary.focus({ preventScroll: true });
  } catch (_) {
    temporary.focus();
  }
  temporary.select();
  temporary.setSelectionRange(0, value.length);

  let copied = false;
  try {
    copied = document.execCommand("copy");
  } catch (_) {
    copied = false;
  }
  temporary.remove();
  return copied;
}

async function copyText(value) {
  let copied = legacyCopy(value);

  if (!copied && window.isSecureContext && navigator.clipboard?.writeText) {
    try {
      await navigator.clipboard.writeText(value);
      copied = true;
    } catch (_) {
      copied = false;
    }
  }

  return copied;
}

function resetCopyFeedback() {
  window.clearTimeout(copyReset);
  if (copyButton) (copyLabel || copyButton).textContent = copyCaption;
  if (copyStatus) copyStatus.textContent = "";
}

async function copyNotice() {
  resetCopyFeedback();
  const copied = await copyText(getNoticeValue());
  if (!copied) {
    const selection = window.getSelection();
    if (selection) {
      const range = document.createRange();
      range.selectNodeContents(noticeText);
      selection.removeAllRanges();
      selection.addRange(range);
    }
  }

  const resultText = copied ? copyButton.dataset.success : copyButton.dataset.failure;
  (copyLabel || copyButton).textContent = resultText;
  copyStatus.textContent = resultText;
  copyReset = window.setTimeout(resetCopyFeedback, 2200);
}

if (copyButton && noticeText && copyStatus) {
  copyButton.addEventListener("click", copyNotice);
}

function setupAttachmentMode(template) {
  const menu = document.querySelector(".breadcrumbs .language-menu");
  const count = document.querySelector(".notice-card__status > span");
  if (!template || !menu || !noticeText || !count) return;

  const original = Array.from(noticeText.querySelectorAll(".code-line"));
  const ranges = JSON.parse(template.dataset.attachmentMode);
  const en = document.documentElement.lang === "en";
  const short = [];
  let cursor = 0;
  for (const [start, end] of ranges) {
    if (start < cursor || start >= end || end > original.length) return;
    for (; cursor < start; cursor++) short.push(original[cursor].textContent);
    if (short.length && short.at(-1)) short.push("");
    short.push(en ? "- See the attachment" : "- 첨부파일 참조");
    if (original[end]?.textContent) short.push("");
    cursor = end;
  }
  for (; cursor < original.length; cursor++) short.push(original[cursor].textContent);

  const button = template.content.querySelector("button");
  const separator = menu.previousElementSibling.cloneNode(true);
  menu.after(separator, button);
  const fullCount = count.textContent;
  function render() {
    const on = location.hash === "#attachment";
    if (button.getAttribute("aria-checked") === String(on)) return;
    resetCopyFeedback();
    button.setAttribute("aria-checked", String(on));
    button.querySelector("span").textContent = on ? "O" : "X";
    if (on) {
      const compact = document.createDocumentFragment();
      short.forEach((text, i) => {
        const line = original[0].cloneNode(true);
        line.dataset.line = String(i + 1);
        line.querySelector(".line-content").textContent = text;
        compact.appendChild(line);
      });
      noticeText.replaceChildren(compact);
    } else {
      noticeText.replaceChildren(...original);
    }
    count.textContent = on ? fullCount.replace(/\d+ lines$/, short.length + " lines") : fullCount;
    for (const link of menu.querySelectorAll("a")) link.hash = on ? "attachment" : "";
  }
  button.addEventListener("click", () => {
    const url = new URL(location.href);
    url.hash = url.hash === "#attachment" ? "" : "attachment";
    history.replaceState(history.state, "", url);
    render();
  });
  window.addEventListener("hashchange", render);
  render();
}

function saveTableFile(file, name) {
  const url = URL.createObjectURL(file);
  const link = document.createElement("a");
  link.href = url;
  link.download = name;
  document.body.appendChild(link);
  link.click();
  link.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 60000);
}

async function setupTableExport(panel) {
  const bytes = selector => Uint8Array.from(
    atob(panel.querySelector(selector).content.textContent.trim()), ch => ch.charCodeAt(0));
  const stem = panel.dataset.name;
  const type = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet";
  panel.querySelector("[data-save-xlsx]").addEventListener("click", () => {
    saveTableFile(new Blob([bytes("[data-xlsx]")], { type }), stem + ".xlsx");
  });
  const details = panel.querySelector("details");
  const status = panel.querySelector('[role="status"]');
  const en = document.documentElement.lang === "en";
  const copyXml = panel.querySelector("[data-copy-xml]");
  const textLink = document.querySelector(".toolbar a[download]");
  // Only replace the text download when this page actually includes a table.
  // Older notices and size-limited publications keep the original toolbar.
  copyXml.disabled = true;
  textLink?.replaceWith(copyXml);
  details.hidden = true;
  panel.hidden = false;
  // Decode before the user clicks to keep the clipboard call within the user gesture.
  try {
    const stream = new Blob([bytes("[data-xml]")]).stream().pipeThrough(new DecompressionStream("deflate"));
    const xml = await new Response(stream).text();
    let clearStatus;
    copyXml.addEventListener("click", async () => {
      window.clearTimeout(clearStatus);
      if (await copyText(xml)) {
        panel.querySelector("textarea")?.remove();
        status.textContent = en ? "Excel XML copied." : "엑셀용 XML을 복사했습니다.";
        clearStatus = window.setTimeout(() => { status.textContent = ""; }, 3500);
        return;
      }
      status.textContent = en
        ? "Automatic copy is unavailable. Copy the selected XML below."
        : "자동 복사가 차단됐습니다. 아래 선택된 XML을 직접 복사하세요.";
      const field = panel.querySelector("textarea") || document.createElement("textarea");
      field.readOnly = true;
      field.spellcheck = false;
      field.setAttribute("aria-label", en ? "Excel XML" : "엑셀용 XML");
      field.value = xml;
      panel.appendChild(field);
      field.focus();
      field.select();
    });
    copyXml.disabled = false;
    details.hidden = false;
  } catch {
    // The native Excel download is independent of browser decompression support.
    if (textLink) copyXml.replaceWith(textLink);
    else copyXml.remove();
    const hint = document.createElement("p");
    hint.textContent = en ? "Use a current browser to copy Excel XML." : "엑셀용 XML 복사는 최신 브라우저에서 이용할 수 있습니다.";
    panel.appendChild(hint);
  }
}

const tablePanel = document.querySelector(".table-export");
if (tablePanel) {
  setupTableExport(tablePanel);
  setupAttachmentMode(tablePanel.querySelector("[data-attachment-mode]"));
}

const noticeSearch = document.getElementById("notice-search");
const noticeCount = document.getElementById("notice-count");
const searchEmpty = document.getElementById("notice-search-empty");

if (noticeSearch && noticeCount && searchEmpty) {
  const normalize = (value) => value.normalize("NFKC").toLowerCase().trim();
  const rows = Array.from(document.querySelectorAll(".notice-list__row"), (row) => ({
    element: row,
    text: normalize([
      row.querySelector(".notice-list__title").textContent,
      row.querySelector(".notice-list__number").textContent,
      row.dataset.noticeId,
    ].join(" ")),
  }));

  noticeSearch.parentElement.hidden = rows.length === 0;
  noticeSearch.addEventListener("input", () => {
    const query = normalize(noticeSearch.value);
    const terms = query.split(/\s+/);
    let matches = 0;
    for (const { element, text } of rows) {
      const visible = terms.every((term) => text.includes(term));
      element.hidden = !visible;
      if (visible) matches++;
    }
    searchEmpty.hidden = matches !== 0;
    noticeCount.textContent = query ? "검색 결과 " + matches + "건" : "총 " + rows.length + "건";
  });
}
