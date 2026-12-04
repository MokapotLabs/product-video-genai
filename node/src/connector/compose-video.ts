import { copyFileSync, renameSync, rmSync } from 'node:fs';
import type { VideoResult, VoicedProduct } from '../../generated/types.ts';
import { setting } from '../settings.ts';
import { Job } from '../support/job.ts';
import { executable, run } from '../support/process.ts';
import type { StageTelemetry } from '../support/telemetry.ts';
import { font, textWidth } from '../video/slide-artwork.ts';

/** Quote exactly like PHP's escapeshellarg, so every edition writes the same render.sh. */
const shellQuote = (argument: string): string => `'${argument.replaceAll("'", "'\\''")}'`;

/** FFmpeg drawtext sizes are pixels; measure at the same pixel size. */
function fit(path: string, text: string, size: number, width: number): number {
  while (size > 20 && textWidth(path, size, text) > width) {
    size--;
  }
  return size;
}

function timestamp(ms: number): string {
  const pad = (value: number, length = 2): string => String(value).padStart(length, '0');
  return `${pad(Math.floor(ms / 3600000))}:${pad(Math.floor(ms / 60000) % 60)}:${pad(Math.floor(ms / 1000) % 60)},${pad(ms % 1000, 3)}`;
}

const frameAt = (ms: number): number => Math.ceil(ms * 30 / 1000);

export async function composeVideo(voiced: VoicedProduct, event: StageTelemetry): Promise<VideoResult> {
  const product = voiced.prepared.product;
  const job = new Job(product.jobId);
  const ffmpeg = executable(setting('FFMPEG_BIN', 'ffmpeg'));
  const argv = [ffmpeg ?? 'ffmpeg', '-hide_banner', '-loglevel', 'warning', '-nostdin', '-y', '-filter_complex_threads', '2'];
  const regular = font('regular');
  const bold = font('bold');
  const filters: string[] = [];
  const storyboard: Record<string, unknown>[] = [];
  const srt: string[] = [];
  for (const [i, beat] of voiced.beats.entries()) {
    const slide = voiced.prepared.slides[i];
    const number = i + 1;
    const shot = `shot-${number}.jpg`;
    const graphics = `graphics-${number}.png`;
    argv.push('-i', shot, '-i', graphics);
    const cap = `caption-${number}.txt`;
    job.write(cap, beat.caption);
    const size = fit(regular, beat.caption, 32, 800);
    const frames = frameAt(beat.endMs) - frameAt(beat.startMs);
    const lastFrame = Math.max(1, frames - 1);
    const progress = `(0.5-0.5*cos(PI*on/${lastFrame}))`;
    const zoom = i === 2 ? `1.084-0.064*${progress}` : `1.020+0.064*${progress}`;
    const direction = i === 1 ? '-' : '+';
    const photoInput = i * 2;
    const graphicInput = photoInput + 1;
    filters.push(`[${photoInput}:v]scale=1620:2880,zoompan=z='${zoom}':`
      + `x='iw/2-iw/zoom/2${direction}22*${progress}':y='ih/2-ih/zoom/2':`
      + `d=${frames}:s=1080x1920:fps=30,setsar=1,format=yuv420p[shot${i}]`);
    let layers = `[shot${i}][${graphicInput}:v]overlay=eof_action=repeat:shortest=0`
      + `,drawtext=fontfile=caption-font.ttf:textfile=${cap}:expansion=none:`
      + `fontcolor=0xDED9CB:fontsize=${size}:x=96:y=1608`;
    if (i === 1) {
      for (const [j, spec] of product.specs.slice(0, 3).entries()) {
        const text = `—  ${spec}`;
        const file = `benefit-${j}.txt`;
        job.write(file, text);
        const beatSeconds = (beat.endMs - beat.startMs) / 1000;
        const reveal = (j === 0 ? 0.10 : beatSeconds * j / 3).toFixed(3);
        const y = 1360 + 62 * j;
        const specSize = fit(bold, text, 39, 840);
        layers += `,drawtext=fontfile=bold-font.ttf:textfile=${file}:expansion=none:`
          + `fontcolor=0xF5EFE1:fontsize=${specSize}:y=${y}:`
          + `x='96+20*max(0,1-(t-${reveal})/0.28)':alpha='clip((t-${reveal})/0.28,0,1)'`;
      }
    }
    filters.push(`${layers},format=yuv420p[v${i}]`);
    srt.push(`${i + 1}\n${timestamp(beat.startMs)} --> ${timestamp(beat.endMs)}\n${beat.caption}`);
    storyboard.push({ slide, shot, graphics, startMs: beat.startMs, endMs: beat.endMs,
      caption: beat.caption, narration: beat.narration });
  }
  filters.push('[v0][v1][v2]concat=n=3:v=1:a=0[v]');
  try {
    copyFileSync(regular, job.path('caption-font.ttf'));
    copyFileSync(bold, job.path('bold-font.ttf'));
  } catch (error) {
    throw new Error('Could not stage video fonts.', { cause: error });
  }
  argv.push('-i', voiced.audio, '-filter_complex', filters.join(';'),
    '-map', '[v]', '-map', `${voiced.beats.length * 2}:a:0`,
    '-c:v', 'libx264', '-threads', '2', '-preset', 'fast',
    '-crf', '17', '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-b:a', '128k', '-movflags', '+faststart',
    'video.mp4');
  job.write('render.sh', '#!/bin/sh\nset -eu\ncd "$(dirname "$0")"\n' + argv.map(shellQuote).join(' ') + '\n');
  job.write('captions.srt', srt.join('\n\n') + '\n');
  job.write('storyboard.json', JSON.stringify({
    title: product.title, offer: product.price, discount: product.badge,
    affiliateUrl: product.affiliateUrl, audio: voiced.audio, beats: storyboard,
  }, null, 4));
  event.adapter = 'storyboard';
  let warning = 'FFmpeg is unavailable. The storyboard contains the render command, slides, captions and voiceover.';
  if (ffmpeg !== null) {
    try {
      await run([...argv.slice(0, -1), 'video.partial.mp4'], job.dir, 100, job.path('ffmpeg.log'));
      try {
        renameSync(job.path('video.partial.mp4'), job.path('video.mp4'));
      } catch (error) {
        throw new Error('Could not publish video.', { cause: error });
      }
      event.adapter = 'ffmpeg';
      event.output = `output/${job.id}/video.mp4`;
      return { jobId: job.id, status: 'rendered', video: 'video.mp4', affiliateUrl: product.affiliateUrl, warning: '' };
    } catch {
      rmSync(job.path('video.partial.mp4'), { force: true });
      warning = 'FFmpeg could not finish rendering. See ffmpeg.log and the storyboard bundle.';
    }
  }
  event.warning = warning;
  return { jobId: job.id, status: 'storyboard', video: '', affiliateUrl: product.affiliateUrl, warning };
}
