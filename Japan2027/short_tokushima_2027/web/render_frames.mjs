#!/usr/bin/env node
/**
 * Headless Chrome frame capture via puppeteer-core -> PNG QA stills or full BT.709 MP4.
 * Usage:
 *   node web/render_frames.mjs --qa-stills
 *   node web/render_frames.mjs
 */
import fs from 'fs';
import http from 'http';
import path from 'path';
import { spawn } from 'child_process';
import { createRequire } from 'module';

const require = createRequire(import.meta.url);
const puppeteer = require('/home/antigravity/.cache/puppeteer-tools/node_modules/puppeteer-core');

const BASE_DIR = path.resolve(path.dirname(new URL(import.meta.url).pathname), '..');
const QA_DIR = path.join(BASE_DIR, 'qa');
const OUT_DIR = path.join(BASE_DIR, 'output');
const AUDIO_PATH = path.join(BASE_DIR, 'audio', 'final_audio_master.m4a');
const MP4_OUT = path.join(OUT_DIR, 'japan2027_tokushima_route_short.mp4');

fs.mkdirSync(QA_DIR, { recursive: true });
fs.mkdirSync(OUT_DIR, { recursive: true });

const QA_ONLY = process.argv.includes('--qa-stills');

const MIME = {
  '.html': 'text/html; charset=utf-8',
  '.json': 'application/json; charset=utf-8',
  '.js':   'application/javascript; charset=utf-8',
  '.css':  'text/css; charset=utf-8',
  '.png':  'image/png',
};

function startServer() {
  return new Promise((resolve) => {
    const srv = http.createServer((req, res) => {
      const urlPath = (req.url || '/').split('?')[0];
      const filePath = path.join(BASE_DIR, urlPath === '/' ? 'web/index.html' : urlPath.replace(/^\/+/, ''));
      if (!filePath.startsWith(BASE_DIR) || !fs.existsSync(filePath)) {
        res.writeHead(404); res.end('Not found'); return;
      }
      const ext = path.extname(filePath);
      res.writeHead(200, { 'Content-Type': MIME[ext] || 'application/octet-stream' });
      fs.createReadStream(filePath).pipe(res);
    });
    srv.listen(0, '127.0.0.1', () => {
      const { port } = srv.address();
      resolve({ srv, url: `http://127.0.0.1:${port}/web/index.html` });
    });
  });
}

async function main() {
  const { srv, url } = await startServer();
  const browser = await puppeteer.launch({
    executablePath: '/usr/bin/google-chrome',
    headless: 'new',
    args: ['--no-sandbox', '--disable-setuid-sandbox', '--disable-dev-shm-usage', '--font-render-hinting=none'],
  });

  try {
    const page = await browser.newPage();
    await page.setViewport({ width: 1080, height: 1920, deviceScaleFactor: 1 });
    await page.goto(url, { waitUntil: 'networkidle0', timeout: 60000 });
    await page.waitForFunction(() => window.__READY__ === true || window.__ERROR__, { timeout: 60000 });
    const err = await page.evaluate(() => window.__ERROR__ || null);
    if (err) throw new Error(`Page init error: ${err}`);
    await page.evaluate(() => document.fonts.ready);

    const tl = await page.evaluate(() => window.__TIMELINE__);

    if (QA_ONLY) {
      console.log(`Rendering QA beat stills (${tl.beats.length} beats)...`);
      for (let i = 0; i < tl.beats.length; i++) {
        const b = tl.beats[i];
        const frac = b.id === 'summary' ? 0.65 : (b.id === 'intro' ? 0.55 : 0.68);
        const t = b.start + b.duration * frac;
        const dataUrl = await page.evaluate((timeSec) => {
          window.renderAtTime(timeSec);
          return document.getElementById('c').toDataURL('image/png');
        }, t);
        const buf = Buffer.from(dataUrl.split(',')[1], 'base64');
        const pngPath = path.join(QA_DIR, `beat_${String(i + 1).padStart(2, '0')}_${b.id}.png`);
        fs.writeFileSync(pngPath, buf);
        console.log(`  Saved ${path.basename(pngPath)} (t=${t.toFixed(2)}s)`);
      }
      // Build 3x3 contact sheet using ffmpeg
      await new Promise((resolve, reject) => {
        const ff = spawn('ffmpeg', [
          '-y', '-pattern_type', 'glob', '-i', path.join(QA_DIR, 'beat_*.png'),
          '-vf', 'scale=360:640,tile=3x3:padding=8:color=0x192A38',
          path.join(QA_DIR, 'qa_beats_contact_sheet.png'),
        ], { stdio: 'inherit' });
        ff.on('exit', (code) => code === 0 ? resolve() : reject(new Error(`ffmpeg tile exited ${code}`)));
      });
      console.log('Saved qa/qa_beats_contact_sheet.png');
    } else {
      const fps = tl.fps || 30;
      const totalFrames = tl.total_frames;
      console.log(`Encoding full Short: ${totalFrames} frames @ ${fps}fps (${tl.total_duration.toFixed(2)}s)...`);

      const ffArgs = [
        '-y',
        '-f', 'image2pipe',
        '-vcodec', 'mjpeg',
        '-framerate', String(fps),
        '-i', 'pipe:0',
        '-i', AUDIO_PATH,
        '-vf', 'scale=in_range=pc:out_range=tv,format=yuv420p',
        '-c:v', 'libx264',
        '-preset', 'medium',
        '-crf', '18',
        '-pix_fmt', 'yuv420p',
        '-color_range', 'tv',
        '-colorspace', 'bt709',
        '-color_primaries', 'bt709',
        '-color_trc', 'bt709',
        '-c:a', 'aac',
        '-b:a', '192k',
        '-shortest',
        '-movflags', '+faststart',
        MP4_OUT,
      ];
      const ff = spawn('ffmpeg', ffArgs, { stdio: ['pipe', 'inherit', 'inherit'] });
      let ffErr = null;
      ff.on('error', (e) => { ffErr = e; });

      const t0 = Date.now();
      for (let f = 0; f < totalFrames; f++) {
        if (ffErr) throw ffErr;
        const tSec = f / fps;
        const dataUrl = await page.evaluate((ts) => {
          window.renderAtTime(ts);
          return document.getElementById('c').toDataURL('image/jpeg', 0.94);
        }, tSec);
        const buf = Buffer.from(dataUrl.split(',')[1], 'base64');
        if (!ff.stdin.write(buf)) {
          await new Promise((r) => ff.stdin.once('drain', r));
        }
        if ((f + 1) % 150 === 0 || f === totalFrames - 1) {
          const el = ((Date.now() - t0) / 1000).toFixed(1);
          console.log(`  Frame ${f + 1}/${totalFrames} (${((f + 1) * 100 / totalFrames).toFixed(1)}%) — ${el}s`);
        }
      }
      ff.stdin.end();
      await new Promise((resolve, reject) => {
        ff.on('exit', (code) => code === 0 ? resolve() : reject(new Error(`ffmpeg exited ${code}`)));
      });
      // Save thumbnail from summary beat
      const sumBeat = tl.beats.find((b) => b.id === 'summary');
      const thumbUrl = await page.evaluate((ts) => {
        window.renderAtTime(ts);
        return document.getElementById('c').toDataURL('image/png');
      }, sumBeat.start + sumBeat.duration * 0.65);
      fs.writeFileSync(path.join(OUT_DIR, 'thumbnail.png'), Buffer.from(thumbUrl.split(',')[1], 'base64'));
      console.log(`Encoded MP4: ${MP4_OUT}`);
    }
  } finally {
    await browser.close();
    srv.close();
  }
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});
