"use strict";

const copyButton = document.getElementById("copy-all");
const noticeText = document.getElementById("notice-text");
const copyStatus = document.getElementById("copy-status");
const copyLabel = copyButton?.querySelector("span");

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

async function copyNotice() {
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

  const original = copyLabel?.textContent || copyButton.textContent;
  const resultText = copied ? copyButton.dataset.success : copyButton.dataset.failure;
  if (copyLabel) {
    copyLabel.textContent = resultText;
  } else {
    copyButton.textContent = resultText;
  }
  copyStatus.textContent = resultText;

  window.setTimeout(() => {
    if (copyLabel) {
      copyLabel.textContent = original;
    } else {
      copyButton.textContent = original;
    }
    copyStatus.textContent = "";
  }, 2200);
}

if (copyButton && noticeText && copyStatus) {
  copyButton.addEventListener("click", copyNotice);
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
  details.hidden = true;
  panel.hidden = false;
  // Decode before the user clicks to keep the clipboard call within the user gesture.
  try {
    const stream = new Blob([bytes("[data-xml]")]).stream().pipeThrough(new DecompressionStream("deflate"));
    const xml = await new Response(stream).text();
    panel.querySelector("[data-save-xml]").addEventListener("click", () => {
      saveTableFile(new Blob([xml], { type: "text/plain;charset=utf-8" }), stem + ".xml.txt");
    });
    panel.querySelector("[data-copy-xml]").addEventListener("click", async () => {
      const copied = await copyText(xml);
      status.textContent = copied
        ? (en ? "XML copied." : "서식이 포함된 XML을 복사했습니다.")
        : (en ? "Copy failed. Save the text file instead." : "복사하지 못했습니다. 서식 텍스트를 저장해 주세요.");
    });
    details.hidden = false;
  } catch {
    // The native Excel download is independent of browser decompression support.
    const hint = document.createElement("p");
    hint.textContent = en ? "Use a current browser to copy formatted text." : "서식 텍스트 복사는 최신 브라우저에서 이용할 수 있습니다.";
    panel.appendChild(hint);
  }
}

const tablePanel = document.querySelector(".table-export");
if (tablePanel) setupTableExport(tablePanel);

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
