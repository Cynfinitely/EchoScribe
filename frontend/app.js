const API_BASE_URL =
  window.location.protocol === 'file:' ? 'http://localhost:8000' : '';

const MAX_FILE_SIZE = 500 * 1024 * 1024;
const VALID_EXTENSIONS =
  /\.(mp4|avi|mov|mkv|flv|wmv|webm|m4v|mpg|mpeg|mp3|wav|m4a|ogg)$/i;
let selectedFile = null;
let transcriptionData = null;
let transcribeController = null;

const uploadArea = document.getElementById('uploadArea');
const fileInput = document.getElementById('fileInput');
const transcribeBtn = document.getElementById('transcribeBtn');
const modelSelect = document.getElementById('modelSelect');
const languageSelect = document.getElementById('languageSelect');
const inlineError = document.getElementById('inlineError');
const statusBanner = document.getElementById('statusBanner');
const statusBannerText = document.getElementById('statusBannerText');
const retryConnectionBtn = document.getElementById('retryConnectionBtn');

const uploadSection = document.getElementById('uploadSection');
const processingSection = document.getElementById('processingSection');
const resultsSection = document.getElementById('resultsSection');
const errorSection = document.getElementById('errorSection');

const processingStatus = document.getElementById('processingStatus');
const errorMessage = document.getElementById('errorMessage');
const transcriptionContent = document.getElementById('transcriptionContent');
const detectedLanguage = document.getElementById('detectedLanguage');
const videoDuration = document.getElementById('videoDuration');
const modelUsed = document.getElementById('modelUsed');
const segmentsList = document.getElementById('segmentsList');

const copyBtn = document.getElementById('copyBtn');
const downloadTxtBtn = document.getElementById('downloadTxtBtn');
const downloadSrtBtn = document.getElementById('downloadSrtBtn');
const downloadJsonBtn = document.getElementById('downloadJsonBtn');
const newTranscriptionBtn = document.getElementById('newTranscriptionBtn');
const retryBtn = document.getElementById('retryBtn');
const cancelBtn = document.getElementById('cancelBtn');
const uploadTitle = document.getElementById('uploadTitle');
const uploadHint = document.getElementById('uploadHint');

uploadArea.addEventListener('click', () => fileInput.click());
uploadArea.addEventListener('keydown', event => {
  if (event.key === 'Enter' || event.key === ' ') {
    event.preventDefault();
    fileInput.click();
  }
});
fileInput.addEventListener('change', handleFileSelect);
transcribeBtn.addEventListener('click', handleTranscribe);
copyBtn.addEventListener('click', handleCopy);
document
  .getElementById('downloadVttBtn')
  .addEventListener('click', () => handleDownload('vtt'));
downloadTxtBtn.addEventListener('click', () => handleDownload('txt'));
downloadSrtBtn.addEventListener('click', () => handleDownload('srt'));
downloadJsonBtn.addEventListener('click', () => handleDownload('json'));
newTranscriptionBtn.addEventListener('click', () => resetApp(true));
retryBtn.addEventListener('click', () => {
  showSection('upload');
  if (selectedFile) {
    transcribeBtn.disabled = !modelSelect.value;
  }
});
cancelBtn.addEventListener('click', cancelTranscription);
retryConnectionBtn.addEventListener('click', checkBackendConnection);

uploadArea.addEventListener('dragover', event => {
  event.preventDefault();
  uploadArea.classList.add('drag-over');
});

uploadArea.addEventListener('dragleave', () => {
  if (uploadArea.contains(event.relatedTarget)) return;
  uploadArea.classList.remove('drag-over');
});

uploadArea.addEventListener('drop', event => {
  event.preventDefault();
  uploadArea.classList.remove('drag-over');
  const files = event.dataTransfer.files;
  if (files.length > 0) {
    handleFileSelect({ target: { files } });
  }
});

function showInlineError(message) {
  inlineError.textContent = message;
  inlineError.classList.remove('hidden');
}

function clearInlineError() {
  inlineError.textContent = '';
  inlineError.classList.add('hidden');
}

function handleFileSelect(event) {
  const file = event.target.files[0];
  if (!file) return;

  if (!VALID_EXTENSIONS.test(file.name)) {
    resetApp(true);
    showInlineError(
      'That file type is not supported. Choose a video or audio file.'
    );
    return;
  }

  if (file.size === 0) {
    resetApp(true);
    showInlineError('The selected file is empty.');
    return;
  }

  if (file.size > MAX_FILE_SIZE) {
    resetApp(true);
    showInlineError('File is larger than 500MB. Choose a smaller file.');
    return;
  }

  clearInlineError();
  selectedFile = file;
  displaySelectedFile(file);
  transcribeBtn.disabled = !modelSelect.value;
}

function displaySelectedFile(file) {
  const fileSize = (file.size / (1024 * 1024)).toFixed(2);
  uploadTitle.textContent = 'File selected';
  uploadHint.textContent = `${file.name} (${fileSize} MB)`;
}

function buildFormData() {
  const formData = new FormData();
  formData.append('file', selectedFile);
  formData.append('model', modelSelect.value);
  if (languageSelect.value) {
    formData.append('language', languageSelect.value);
  }
  return formData;
}

async function handleTranscribe() {
  if (!selectedFile) return;

  transcribeController = new AbortController();
  showSection('processing');
  processingStatus.textContent = 'Processing your file…';

  try {
    const response = await fetch(`${API_BASE_URL}/transcribe`, {
      method: 'POST',
      body: buildFormData(),
      signal: transcribeController.signal,
    });

    if (!response.ok) {
      let detail = 'Transcription failed';
      try {
        const error = await response.json();
        detail = error.detail || detail;
      } catch {
        detail = `Transcription failed (${response.status})`;
      }
      throw new Error(detail);
    }

    transcriptionData = await response.json();
    displayResults();
  } catch (error) {
    if (error.name === 'AbortError') {
      showSection('upload');
      return;
    }
    console.error('Transcription error:', error);
    showError(error.message || 'Failed to transcribe video. Please try again.');
  } finally {
    transcribeController = null;
  }
}

function cancelTranscription() {
  if (transcribeController) {
    transcribeController.abort();
  }
  showSection('upload');
}

function displayResults() {
  if (
    !transcriptionData.text.trim() &&
    !transcriptionData.segments?.some(s => s.text.trim())
  ) {
    transcriptionData = null;
    showSection('upload');
    showInlineError(
      'No speech detected. Try another language or choose another recording.'
    );
    languageSelect.focus();
    return;
  }
  showSection('results');
  transcriptionContent.textContent = transcriptionData.text;
  detectedLanguage.textContent = (
    transcriptionData.language || 'unknown'
  ).toUpperCase();
  videoDuration.textContent = formatDuration(transcriptionData.duration);
  modelUsed.textContent = transcriptionData.model_used;
  startReview();
}

async function handleCopy() {
  try {
    await navigator.clipboard.writeText(transcriptionData.text);
    copyBtn.textContent = 'Copied';
    setTimeout(() => {
      copyBtn.textContent = 'Copy';
    }, 2000);
  } catch (error) {
    copyBtn.textContent = 'Copy failed';
    setTimeout(() => {
      copyBtn.textContent = 'Copy';
    }, 2000);
  }
}

function downloadStem() {
  const name = selectedFile?.name || 'transcription';
  return name.replace(/\.[^.]+$/, '') || 'transcription';
}

function triggerDownload(content, filename, mimeType) {
  const blob = new Blob([content], { type: mimeType });
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = url;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  document.body.removeChild(link);
  URL.revokeObjectURL(url);
}

function handleDownload(format) {
  if (!transcriptionData) return;
  const stem = downloadStem();

  if (format === 'vtt') {
    triggerDownload(
      captions(transcriptionData.segments, true),
      stem + '.vtt',
      'text/vtt;charset=utf-8'
    );
    return;
  }
  if (format === 'txt') {
    triggerDownload(transcriptionData.text, `${stem}.txt`, 'text/plain');
    return;
  }

  if (format === 'json') {
    triggerDownload(
      JSON.stringify(transcriptionData, null, 2),
      `${stem}.json`,
      'application/json'
    );
    return;
  }

  triggerDownload(transcriptionData.srt, `${stem}.srt`, 'application/x-subrip');
}

function showSection(section) {
  uploadSection.classList.add('hidden');
  processingSection.classList.add('hidden');
  resultsSection.classList.add('hidden');
  errorSection.classList.add('hidden');

  const sections = {
    upload: uploadSection,
    processing: processingSection,
    results: resultsSection,
    error: errorSection,
  };
  sections[section].classList.remove('hidden');
}

function showError(message) {
  errorMessage.textContent = String(message || '').replace(
    /^Transcription failed:\s*/i,
    ''
  );
  showSection('error');
}

function resetApp(clearFile) {
  if (
    !undoButton.disabled &&
    !window.confirm(
      'Discard your transcript edits? Download a copy first to keep them.'
    )
  )
    return;
  releaseRecording();
  for (const el of [
    transcriptionContent,
    detectedLanguage,
    videoDuration,
    modelUsed,
    playbackHint,
  ])
    el.textContent = '';
  copyBtn.textContent = 'Copy';
  if (clearFile) {
    selectedFile = null;
    fileInput.value = '';
    transcribeBtn.disabled = true;
    uploadTitle.textContent = 'Drop your video or audio here';
    uploadHint.textContent = 'or press Enter to browse';
  }
  transcriptionData = null;
  clearInlineError();
  showSection('upload');
  uploadArea.focus();
}

function formatDuration(seconds) {
  const hours = Math.floor(seconds / 3600);
  const minutes = Math.floor((seconds % 3600) / 60);
  const secs = Math.floor(seconds % 60);

  if (hours > 0) {
    return `${hours}h ${minutes}m ${secs}s`;
  }
  if (minutes > 0) {
    return `${minutes}m ${secs}s`;
  }
  return `${secs}s`;
}

function formatTimestamp(seconds) {
  const total = Math.round(seconds * 1000);
  const minutes = Math.floor(total / 60000);
  const secs = Math.floor(total / 1000) % 60;
  const ms = total % 1000;
  return `${minutes.toString().padStart(2, '0')}:${secs
    .toString()
    .padStart(2, '0')}.${ms.toString().padStart(3, '0')}`;
}

async function checkBackendConnection() {
  try {
    const response = await fetch(`${API_BASE_URL}/models`);
    if (!response.ok) {
      throw new Error('unhealthy');
    }
    const catalog = await response.json();
    modelSelect.replaceChildren(
      ...catalog.models.map(
        model => new Option(model.name + ' — ' + model.description, model.name)
      )
    );
    function updateLanguages() {
      const current = languageSelect.value;
      const model = catalog.models.find(
        item => item.name === modelSelect.value
      );
      const languages = Object.entries(model.languages).sort((a, b) =>
        a[1].localeCompare(b[1])
      );
      languageSelect.replaceChildren(
        new Option('Auto-detect', ''),
        ...languages.map(
          ([code, name]) =>
            new Option(name[0].toUpperCase() + name.slice(1), code)
        )
      );
      languageSelect.value = Object.hasOwn(model.languages, current)
        ? current
        : '';
    }
    modelSelect.value = catalog.default;
    modelSelect.onchange = updateLanguages;
    updateLanguages();
    transcribeBtn.disabled = !selectedFile || !modelSelect.value;
    statusBanner.classList.add('hidden');
  } catch (error) {
    statusBannerText.textContent =
      'Cannot reach the transcription server. Start EchoScribe and try again.';
    statusBanner.classList.remove('hidden');
  }
}

checkBackendConnection();
