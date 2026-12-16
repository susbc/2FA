import jsQR from 'jsqr';

const MAX_FILE_BYTES = 12 * 1024 * 1024;
const MAX_IMAGE_PIXELS = 32_000_000;
const sessions = new WeakMap();

// Limit the RGBA buffer and jsQR's working set, including for large phone photos.
function readFrame(canvas, source, width, height, limit) {
  const scale = Math.min(1, limit / Math.max(width, height));
  const w = Math.round(width * scale);
  const h = Math.round(height * scale);
  if (Math.min(w, h) < 21) return null;
  if (canvas.width !== w) canvas.width = w;
  if (canvas.height !== h) canvas.height = h;
  const ctx = canvas.getContext('2d', { willReadFrequently: true });
  ctx.fillStyle = '#fff';
  ctx.fillRect(0, 0, w, h);
  ctx.drawImage(source, 0, 0, w, h);
  const pixels = ctx.getImageData(0, 0, w, h);
  return jsQR(pixels.data, w, h)?.data?.trim() || null;
}

function requireURI(text) {
  if (!text) throw new Error('没有识别到二维码，请用清晰的原图重试');
  if (!text.startsWith('otpauth://')) throw new Error('请使用两步验证的 otpauth:// 二维码');
  return text;
}

export async function scanImage(file) {
  if (!file?.size || (file.type && !/^image\/(png|jpe?g|webp|gif|bmp|avif|heic|heif)$/i.test(file.type))) {
    throw new Error('请选择可读取的二维码图片');
  }
  if (file.size > MAX_FILE_BYTES) throw new Error('图片不能超过 12 MiB，请先裁剪二维码区域');
  const image = new Image();
  const canvas = document.createElement('canvas');
  const url = URL.createObjectURL(file);
  try {
    await new Promise((resolve, reject) => {
      image.onload = resolve;
      image.onerror = () => reject(new Error('图片无法读取，请换用 PNG 或 JPEG 格式'));
      image.src = url;
    });
    const { naturalWidth: w, naturalHeight: h } = image;
    if (!w || !h || w * h > MAX_IMAGE_PIXELS || Math.max(w, h) > 16384) {
      throw new Error('图片尺寸过大或无效，请先裁剪二维码区域');
    }
    let text;
    try {
      text = readFrame(canvas, image, w, h, 1536);
    } catch {
      throw new Error('无法解析图片，请裁剪二维码区域后重试');
    }
    return requireURI(text);
  } finally {
    URL.revokeObjectURL(url);
    image.removeAttribute('src');
    canvas.width = canvas.height = 0;
  }
}

function cameraError(error) {
  if (error?.name === 'NotAllowedError' || error?.name === 'SecurityError') {
    return new Error('相机权限被拒绝，请在浏览器设置中授权或选择二维码图片');
  }
  if (error?.name === 'NotFoundError') return new Error('未找到可用的摄像头，请选择二维码图片');
  return new Error('无法启动相机，请关闭其他占用相机的应用后重试');
}

export async function startCamera(videoEl, onDecoded, onError) {
  if (!navigator.mediaDevices?.getUserMedia) {
    throw new Error('当前浏览器无法使用相机，请通过 HTTPS 打开或选择二维码图片');
  }
  sessions.get(videoEl)?.();
  const canvas = document.createElement('canvas');
  let stream, timer;
  let stopped = false;

  function stop() {
    if (stopped) return;
    stopped = true;
    sessions.delete(videoEl);
    clearTimeout(timer);
    document.removeEventListener('visibilitychange', visibilityChanged);
    window.removeEventListener('pagehide', stop);
    videoEl.removeEventListener('error', interrupted);
    if (stream) {
      for (const track of stream.getTracks()) {
        track.removeEventListener('ended', interrupted);
        track.stop();
      }
      if (videoEl.srcObject === stream) {
        videoEl.pause();
        videoEl.srcObject = null;
      }
    }
    canvas.width = canvas.height = 0;
  }

  function visibilityChanged() {
    if (document.hidden) stop();
  }

  function interrupted() {
    if (stopped) return;
    stop();
    onError(new Error('相机已中断，请重新打开相机'));
  }

  function scan() {
    if (stopped || document.hidden || !videoEl.isConnected) return stop();
    let text;
    try {
      if (videoEl.readyState >= 2) {
        text = readFrame(canvas, videoEl, videoEl.videoWidth, videoEl.videoHeight, 768);
      }
    } catch {
      return interrupted();
    }
    if (!text) {
      timer = setTimeout(scan, 180);
      return;
    }
    stop();
    try {
      requireURI(text);
    } catch (error) {
      onError(error);
      return;
    }
    onDecoded(text);
  }

  sessions.set(videoEl, stop);
  window.addEventListener('pagehide', stop);
  document.addEventListener('visibilitychange', visibilityChanged);
  try {
    const incoming = await navigator.mediaDevices.getUserMedia({
      video: { facingMode: { ideal: 'environment' } }, audio: false,
    });
    // The permission prompt may outlive the page, the dialog or this session.
    if (stopped || document.hidden || !videoEl.isConnected) {
      for (const track of incoming.getTracks()) track.stop();
      stop();
      return stop;
    }
    stream = incoming;
    for (const track of stream.getTracks()) track.addEventListener('ended', interrupted);
    videoEl.addEventListener('error', interrupted);
    videoEl.muted = true;
    videoEl.playsInline = true;
    videoEl.srcObject = stream;
    await videoEl.play();
    if (!stopped) timer = setTimeout(scan, 0);
    return stop;
  } catch (error) {
    if (stopped) return stop;
    stop();
    throw cameraError(error);
  }
}
