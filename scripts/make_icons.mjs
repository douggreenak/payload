// Renders assets/icon.svg into the PNG, ICO and ICNS files. Needs Node 22+ and Chrome or Chromium.
// Usage: node scripts/make_icons.mjs [path-to-chrome]
import {spawn} from "node:child_process";
import {readFileSync, writeFileSync} from "node:fs";

const root = new URL("..", import.meta.url).pathname;
const chrome = spawn(process.argv[2] || "chromium", ["--headless", "--remote-debugging-port=9334", "about:blank"]);
const sleep = ms => new Promise(r => setTimeout(r, ms));
try {
  let page;
  for (let i = 0; i < 60 && !page; i++) {
    await sleep(500);
    try { page = (await (await fetch("http://127.0.0.1:9334/json")).json()).find(t => t.type === "page"); } catch {}
  }
  const ws = new WebSocket(page.webSocketDebuggerUrl);
  await new Promise(r => ws.onopen = r);
  let id = 0; const wait = {};
  ws.onmessage = e => { const m = JSON.parse(e.data); wait[m.id]?.(m.result); };
  const send = (method, params = {}) => new Promise(r => { wait[++id] = r; ws.send(JSON.stringify({id, method, params})); });
  await send("Emulation.setDefaultBackgroundColorOverride", {color: {r: 0, g: 0, b: 0, a: 0}});
  const svg = readFileSync(root + "assets/icon.svg", "utf8");
  const png = {};
  for (const n of [16, 32, 48, 64, 128, 256, 512, 1024]) {
    await send("Emulation.setDeviceMetricsOverride", {width: n, height: n, deviceScaleFactor: 1, mobile: false});
    const html = `<style>html,body{margin:0}svg{display:block;width:${n}px;height:${n}px}</style>${svg}`;
    await send("Page.navigate", {url: "data:text/html," + encodeURIComponent(html)});
    await sleep(400);
    png[n] = Buffer.from((await send("Page.captureScreenshot")).data, "base64");
  }
  writeFileSync(root + "payload/icon.png", png[256]);
  writeFileSync(root + "assets/icon-512.png", png[512]);

  // ICO: a directory of PNG images.
  const sizes = [16, 32, 48, 64, 128, 256];
  const head = Buffer.alloc(6 + 16 * sizes.length);
  head.writeUInt16LE(1, 2); head.writeUInt16LE(sizes.length, 4);
  let offset = head.length;
  sizes.forEach((n, i) => {
    const at = 6 + 16 * i;
    head.writeUInt8(n % 256, at); head.writeUInt8(n % 256, at + 1);
    head.writeUInt16LE(1, at + 4); head.writeUInt16LE(32, at + 6);
    head.writeUInt32LE(png[n].length, at + 8); head.writeUInt32LE(offset, at + 12);
    offset += png[n].length;
  });
  writeFileSync(root + "assets/icon.ico", Buffer.concat([head, ...sizes.map(n => png[n])]));

  // ICNS: tagged PNG chunks.
  const chunk = (tag, data) => {
    const h = Buffer.alloc(8); h.write(tag); h.writeUInt32BE(data.length + 8, 4);
    return Buffer.concat([h, data]);
  };
  const body = Buffer.concat([["icp4", 16], ["icp5", 32], ["icp6", 64], ["ic07", 128], ["ic08", 256],
    ["ic09", 512], ["ic10", 1024], ["ic11", 32], ["ic12", 64], ["ic13", 256], ["ic14", 512]]
    .map(([tag, n]) => chunk(tag, png[n])));
  writeFileSync(root + "assets/icon.icns", chunk("icns", body));
  console.log("icons written");
} finally {
  chrome.kill();
  process.exit();
}
