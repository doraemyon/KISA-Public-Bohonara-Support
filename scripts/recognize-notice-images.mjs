// Runs on the Actions CPU, never in the Cloudflare Worker or the user's browser.
import fs from "node:fs";
import path from "node:path";
import { createWorker, PSM } from "tesseract.js";

let input = "";
for await (const chunk of process.stdin) input += chunk;
const images = JSON.parse(input).images;
if (!Array.isArray(images) || images.length < 1 || images.length > 6) throw new Error("Invalid OCR image count");
const cachePath = process.env.KISA_OCR_MODEL_DIR || path.resolve(".wrangler/image-ocr-models");
fs.mkdirSync(cachePath, {recursive:true});
const worker = await createWorker(["kor", "eng"], 1, {cachePath});
try {
  await worker.setParameters({tessedit_pageseg_mode:PSM.AUTO, user_defined_dpi:"150"});
  const pages = [];
  for (const image of images) {
    if (typeof image !== "string" || image.length > 12_000_000) throw new Error("Invalid OCR image");
    const {data} = await worker.recognize(Buffer.from(image,"base64"), {}, {text:true,tsv:true});
    pages.push({text:data.text,confidence:data.confidence,tsv:data.tsv});
  }
  process.stdout.write(JSON.stringify({pages}));
} finally {
  await worker.terminate();
}
