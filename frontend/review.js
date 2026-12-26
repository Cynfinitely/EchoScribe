const player = document.getElementById('recording');
const playbackHint = document.getElementById('playbackHint');
const undoButton = document.getElementById('undoEdits');
let originalResult = null;
let mediaUrl = null;

function cueTime(value, vtt) {
  const ms = Math.round(value * 1000);
  return (
    [
      Math.floor(ms / 3600000),
      Math.floor(ms / 60000) % 60,
      Math.floor(ms / 1000) % 60,
    ]
      .map(n => String(n).padStart(2, '0'))
      .join(':') +
    (vtt ? '.' : ',') +
    String(ms % 1000).padStart(3, '0')
  );
}

function captions(segments, vtt = false) {
  const cues = segments
    .filter(s => s.text.trim())
    .map((s, i) => {
      const timing = cueTime(s.start, vtt) + ' --> ' + cueTime(s.end, vtt);
      let text = s.text
        .trim()
        .split(/\r?\n/)
        .filter(line => line.trim())
        .join('\n');
      if (vtt)
        text = text
          .replaceAll('&', '&amp;')
          .replaceAll('<', '&lt;')
          .replaceAll('>', '&gt;');
      return (vtt ? '' : i + 1 + '\n') + timing + '\n' + text + '\n';
    });
  return (vtt ? 'WEBVTT\n\n' : '') + cues.join('\n');
}

function releaseRecording() {
  player.pause();
  player.removeAttribute('src');
  player.load();
  if (mediaUrl) URL.revokeObjectURL(mediaUrl);
  mediaUrl = null;
  originalResult = null;
  undoButton.disabled = true;
  segmentsList.replaceChildren();
  document.querySelector('.segments-details').open = false;
}

function startReview() {
  originalResult = structuredClone(transcriptionData);
  playbackHint.textContent =
    'Select a timestamp to play from that point. Edits update all downloads.';
  mediaUrl = URL.createObjectURL(selectedFile);
  player.src = mediaUrl;
  player.hidden = false;
  displaySegments(transcriptionData.segments || []);
}

function displaySegments(segments) {
  segmentsList.replaceChildren();
  segments.forEach((segment, index) => {
    const row = document.createElement('div');
    row.className = 'segment-item';
    const seek = document.createElement('button');
    seek.className = 'segment-time';
    seek.type = 'button';
    seek.textContent =
      '▶ ' +
      formatTimestamp(segment.start) +
      ' → ' +
      formatTimestamp(segment.end);
    seek.addEventListener('click', () => {
      player.currentTime = segment.start;
      player.play().catch(() => {
        playbackHint.textContent =
          'Unable to play this file. You can still edit and export the transcript.';
      });
    });
    const field = document.createElement('textarea');
    field.setAttribute('aria-label', 'Segment ' + (index + 1));
    field.value = segment.text.trim();
    field.addEventListener('input', () => {
      const initial = originalResult.segments[index].text;
      segment.text = field.value === initial.trim() ? initial : field.value;
      undoButton.disabled = segments.every(
        (s, i) => s.text === originalResult.segments[i].text
      );
      transcriptionData.text = undoButton.disabled
        ? originalResult.text
        : segments
            .map(s => s.text.trim())
            .filter(Boolean)
            .join(' ');
      transcriptionData.srt = undoButton.disabled
        ? originalResult.srt
        : captions(segments);
      transcriptionContent.textContent = transcriptionData.text;
    });
    row.append(seek, field);
    segmentsList.append(row);
  });
}

undoButton.addEventListener('click', () => {
  transcriptionData = structuredClone(originalResult);
  transcriptionContent.textContent = transcriptionData.text;
  displaySegments(transcriptionData.segments);
  undoButton.disabled = true;
});
window.addEventListener('beforeunload', event => {
  if (!undoButton.disabled) {
    event.preventDefault();
    event.returnValue = true;
  }
});
player.addEventListener('error', () => {
  if (!mediaUrl) return;
  player.hidden = true;
  playbackHint.textContent =
    'Preview unavailable in this browser. You can still edit and export the transcript.';
});
player.addEventListener('timeupdate', () => {
  transcriptionData?.segments?.forEach((s, i) => {
    segmentsList.children[i]?.classList.toggle(
      'playing',
      player.currentTime >= s.start && player.currentTime < s.end
    );
  });
});
