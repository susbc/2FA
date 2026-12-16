import assert from 'node:assert/strict';
import test from 'node:test';
import QRCode from 'qrcode';
import { scanImage, startCamera } from '../src/qr.js';

const uri = 'otpauth://totp/Example:alice?secret=JBSWY3DPEHPK3PXP';

// Generate real QR pixels independently of jsQR. Only browser I/O is simulated.
function pixels(text) {
  const { size, data } = QRCode.create(text).modules;
  const edge = (size + 8) * 5;
  const rgba = new Uint8ClampedArray(edge * edge * 4).fill(255);
  for (let y = 0; y < size; ++y) {
    for (let x = 0; x < size; ++x) {
      if (!data[y * size + x]) continue;
      for (let dy = 0; dy < 5; ++dy) {
        for (let dx = 0; dx < 5; ++dx) {
          const i = 4 * (((y + 4) * 5 + dy) * edge + (x + 4) * 5 + dx);
          rgba.fill(0, i, i + 3);
        }
      }
    }
  }
  return { edge, rgba };
}

function browser(t, text = uri) {
  const { edge, rgba } = pixels(text);
  const track = Object.assign(new EventTarget(), { stop: t.mock.fn() });
  const stream = { getTracks: () => [track] };
  const devices = { getUserMedia: t.mock.fn(async () => stream) };
  const canvas = {
    fillRect() {},
    drawImage: t.mock.fn(),
    getImageData: () => ({ data: rgba }),
    getContext() { return this; },
  };
  const doc = Object.assign(new EventTarget(), { hidden: false, createElement: () => canvas });
  const video = Object.assign(new EventTarget(), {
    videoWidth: edge, videoHeight: edge, readyState: 2, isConnected: true,
    play: t.mock.fn(async () => {}), pause: t.mock.fn(), srcObject: null,
  });
  const image = { width: edge, height: edge, error: false };
  class LocalImage {
    set src(url) {
      this.naturalWidth = image.width;
      this.naturalHeight = image.height;
      queueMicrotask(() => image.error ? this.onerror() : this.onload());
    }
    removeAttribute() {}
  }
  const globals = { document: doc, window: new EventTarget(), navigator: { mediaDevices: devices }, Image: LocalImage };
  for (const [name, value] of Object.entries(globals)) {
    const previous = Object.getOwnPropertyDescriptor(globalThis, name);
    Object.defineProperty(globalThis, name, { value, configurable: true });
    t.after(() => {
      if (previous) Object.defineProperty(globalThis, name, previous);
      else delete globalThis[name];
    });
  }
  const revoke = t.mock.method(URL, 'revokeObjectURL');
  return { devices, video, track, stream, image, canvas, rgba, revoke };
}

const file = new Blob(['synthetic image input'], { type: 'image/png' });
const waitFrame = () => new Promise(resolve => setTimeout(resolve, 15));

test('local image QR decoding returns an OTP URI and releases image URLs and canvas buffers', async t => {
  const { canvas, revoke, rgba } = browser(t);
  assert.equal(await scanImage(file), uri);
  assert.equal(revoke.mock.callCount(), 1);
  assert.equal(canvas.width, 0);
  rgba.fill(255);
  await assert.rejects(scanImage(file), /没有识别/);
  assert.equal(revoke.mock.callCount(), 2);
});

test('oversized, unsupported and undecodable images never reach the canvas', async t => {
  const { image, canvas, revoke } = browser(t);
  await assert.rejects(scanImage({ type: 'image/png', size: 13 * 1024 * 1024 }), /12 MiB/);
  await assert.rejects(scanImage(new Blob(['x'], { type: 'image/svg+xml' })), /图片/);
  image.width = image.height = 8192;
  await assert.rejects(scanImage(file), /尺寸/);
  image.error = true;
  await assert.rejects(scanImage(file), /无法读取/);
  assert.equal(canvas.drawImage.mock.callCount(), 0);
  assert.equal(revoke.mock.callCount(), 2);
});

test('other QR codes are rejected without echoing their payload', async t => {
  browser(t, 'https://example.org/private');
  await assert.rejects(scanImage(file), error => error.message.includes('otpauth') && !error.message.includes('private'));
});

test('camera decodes once and stops all tracks before passing the OTP to the caller', async t => {
  const { video, track, devices } = browser(t);
  const decoded = t.mock.fn(() => assert.equal(video.srcObject, null));
  const stop = await startCamera(video, decoded, assert.fail);
  assert.equal(devices.getUserMedia.mock.calls[0].arguments[0].audio, false);
  assert.equal(video.playsInline, true);
  await waitFrame();
  stop();
  assert.deepEqual(decoded.mock.calls.map(call => call.arguments), [[uri]]);
  assert.equal(track.stop.mock.callCount(), 1);
});

test('permission refusal and playback failure are localized and leave no live camera', async t => {
  const { video, track, devices } = browser(t);
  devices.getUserMedia.mock.mockImplementationOnce(async () => { throw new DOMException('private', 'NotAllowedError'); });
  await assert.rejects(startCamera(video, assert.fail, assert.fail), /相机权限/);
  video.play = async () => { throw new Error('play failed'); };
  await assert.rejects(startCamera(video, assert.fail, assert.fail), /无法启动/);
  assert.equal(video.srcObject, null);
  assert.equal(track.stop.mock.callCount(), 1);
});

test('permission granted after leaving the page immediately releases the new stream', async t => {
  const { video, track, devices, stream } = browser(t);
  const pending = Promise.withResolvers();
  devices.getUserMedia = () => pending.promise;
  const open = startCamera(video, assert.fail, assert.fail);
  window.dispatchEvent(new Event('pagehide'));
  pending.resolve(stream);
  const stop = await open;
  stop();
  assert.equal(video.play.mock.callCount(), 0);
  assert.equal(track.stop.mock.callCount(), 1);
});

test('hidden or detached video and ended tracks cancel queued scans', async t => {
  const { video, track, canvas } = browser(t);
  const onError = t.mock.fn();
  await startCamera(video, assert.fail, onError);
  track.dispatchEvent(new Event('ended'));
  assert.equal(onError.mock.callCount(), 1);
  await startCamera(video, assert.fail, onError);
  document.hidden = true;
  document.dispatchEvent(new Event('visibilitychange'));
  assert.equal(video.srcObject, null);
  document.hidden = false;
  await startCamera(video, assert.fail, onError);
  video.isConnected = false;
  await waitFrame();
  assert.equal(track.stop.mock.callCount(), 3);
  assert.equal(canvas.drawImage.mock.callCount(), 0);
  assert.equal(onError.mock.callCount(), 1);
});
