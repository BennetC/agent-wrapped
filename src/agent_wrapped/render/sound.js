// Original score for the Wrapped story. Notes are MIDI pitches and time is in seconds.
const BPM = 112;
const beat = 60 / BPM;
const BAR_SECONDS = 4 * beat;
const mix = { bed: 0.36, cue: 0.43 };

function note(context, output, time, pitch, duration, level, voice = 'sine') {
  const oscillator = context.createOscillator();
  const envelope = context.createGain();
  const attack = voice === 'sine' ? 0.008 : 0.026;
  const end = time + duration;
  oscillator.type = voice;
  oscillator.frequency.value = 440 * 2 ** ((pitch - 69) / 12);
  envelope.gain.setValueAtTime(0.0001, time);
  envelope.gain.exponentialRampToValueAtTime(level, time + attack);
  envelope.gain.exponentialRampToValueAtTime(0.0001, end);
  oscillator.connect(envelope).connect(output);
  oscillator.start(time);
  oscillator.stop(end);
}

function kick(context, output, time, level) {
  const oscillator = context.createOscillator();
  const envelope = context.createGain();
  oscillator.frequency.setValueAtTime(123, time);
  oscillator.frequency.exponentialRampToValueAtTime(47, time + 0.12);
  envelope.gain.setValueAtTime(0.0001, time);
  envelope.gain.exponentialRampToValueAtTime(level, time + 0.009);
  envelope.gain.exponentialRampToValueAtTime(0.0001, time + 0.23);
  oscillator.connect(envelope).connect(output);
  oscillator.start(time);
  oscillator.stop(time + 0.24);
}

function noiseBuffer(context) {
  const buffer = context.createBuffer(1, Math.ceil(context.sampleRate * 0.4), context.sampleRate);
  const samples = buffer.getChannelData(0);
  let seed = 7463;
  for (let index = 0; index < samples.length; index++) {
    seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0;
    samples[index] = (seed / 2 ** 32) * 2 - 1;
  }
  return buffer;
}

function percussion(context, output, noise, time, duration, level, frequency) {
  const source = context.createBufferSource();
  const filter = context.createBiquadFilter();
  const envelope = context.createGain();
  source.buffer = noise;
  filter.type = 'bandpass';
  filter.frequency.value = frequency;
  filter.Q.value = 0.65;
  envelope.gain.setValueAtTime(0.0001, time);
  envelope.gain.exponentialRampToValueAtTime(level, time + 0.006);
  envelope.gain.exponentialRampToValueAtTime(0.0001, time + duration);
  source.connect(filter).connect(envelope).connect(output);
  source.start(time);
  source.stop(time + duration);
}

function renderSoundtrack() {
  const sampleRate = 44100;
  const chords = [
    { bass: 42, pad: [54, 57, 64, 68], motif: [73, 76, 80] }, // F-sharp minor 9
    { bass: 38, pad: [57, 61, 64, 66], motif: [76, 78, 73] }, // D major 9
    { bass: 45, pad: [57, 61, 68, 71], motif: [76, 83, 80] }, // A major 9
    { bass: 40, pad: [56, 59, 64, 66], motif: [71, 76, 78] }, // E add 9
  ];
  const bars = [...chords, ...chords];
  const length = Math.round(bars.length * 4 * beat * sampleRate);
  const render = new OfflineAudioContext(2, length, sampleRate);
  const noise = noiseBuffer(render);
  const drums = render.createGain();
  const harmony = render.createBiquadFilter();
  const melody = render.createStereoPanner();
  const room = render.createDelay(0.5);
  const reflection = render.createGain();
  harmony.type = 'lowpass';
  harmony.frequency.value = 1900;
  melody.pan.value = -0.17;
  room.delayTime.value = beat * 0.75;
  reflection.gain.value = 0.18;
  drums.connect(render.destination);
  harmony.connect(render.destination);
  melody.connect(harmony);
  melody.connect(room).connect(reflection).connect(harmony);

  bars.forEach(({bass, pad, motif}, bar) => {
    const at = bar * BAR_SECONDS;
    pad.forEach((pitch, index) => {
      note(render, harmony, at + 0.055 + index * 0.013, pitch, beat * 3.72, 0.026, 'triangle');
      note(render, harmony, at + beat * 2.12 + index * 0.011, pitch, beat * 1.65, 0.014);
    });
    [0, 0.77, 1.51, 2.51, 3.24].forEach((position, index) => {
      const pitch = index === 4 && bar % 2 === 0 ? bass + 12 : bass;
      note(render, harmony, at + position * beat + 0.014, pitch, beat * 0.47, 0.108, 'triangle');
    });
    [0, 1.5, 2.75].forEach((position, index) => kick(render, drums, at + position * beat, index === 0 ? 0.27 : 0.17));
    [1, 3].forEach(position => percussion(render, drums, noise, at + position * beat + 0.016, 0.13, 0.14, 1850));
    [0.52, 1.53, 2.51, 3.52, 3.76].forEach((position, index) => {
      percussion(render, drums, noise, at + position * beat, 0.062, index === 4 ? 0.043 : 0.06, 7200);
    });
    const positions = bar % 2 === 0 ? [0.49, 1.23, 2.38] : [0.75, 1.75, 2.23];
    motif.forEach((pitch, index) => {
      const time = at + positions[index] * beat;
      note(render, melody, time, pitch, beat * 0.46, 0.047, 'triangle');
      note(render, melody, time + 0.009, pitch + 12, beat * 0.26, 0.009);
    });
  });
  return render.startRendering();
}

function playCue(context, output, noise, name, time) {
  if (name === 'opening') {
    [69, 73, 76, 83].forEach((pitch, index) => {
      note(context, output, time + index * 0.091, pitch, 0.38, 0.11, 'triangle');
      note(context, output, time + index * 0.091 + 0.03, pitch + 12, 0.23, 0.021);
    });
  } else if (name === 'streak') {
    [0, 0.15, 0.28, 0.39, 0.48].forEach((offset, index) => {
      percussion(context, output, noise, time + offset, 0.09, 0.075 + index * 0.018, 1300 + index * 220);
    });
    kick(context, output, time + 0.56, 0.25);
    [66, 73, 78].forEach(pitch => note(context, output, time + 0.56, pitch, 0.44, 0.07, 'triangle'));
  } else if (name === 'models') {
    note(context, output, time, 69, 0.31, 0.09, 'triangle');
    note(context, output, time + 0.12, 76, 0.45, 0.11, 'triangle');
    note(context, output, time + 0.12, 85, 0.52, 0.03);
  } else if (name === 'finale') {
    [57, 64, 68, 73, 76].forEach((pitch, index) => {
      note(context, output, time + index * 0.049, pitch, 1.4 - index * 0.07, 0.088, 'triangle');
      note(context, output, time + 0.12 + index * 0.05, pitch + 12, 0.73, 0.018);
    });
  }
}

function createWrappedSound(button, notify, lastChapter, clockChanged) {
  let context;
  let master;
  let noise;
  let bufferPromise;
  let loop;
  let chapter = 0;
  let enabled = false;
  let startWithPlay = true;
  let revision = 0;
  const cueLanes = new Set();

  function setEnabled(value) {
    enabled = value;
    button.setAttribute('aria-pressed', String(value));
    button.querySelector('.sound-label').textContent = value ? 'Sound on' : 'Sound off';
  }

  function fade(node, value, timeConstant) {
    const time = context.currentTime;
    node.gain.cancelScheduledValues(time);
    node.gain.setTargetAtTime(value, time, timeConstant);
  }

  function stopLoop(timeConstant) {
    if (!loop) return;
    fade(loop.level, 0, timeConstant);
    loop.source.stop(context.currentTime + timeConstant * 6);
    loop = undefined;
    clockChanged();
  }

  function queueCue(name, target) {
    if (!enabled || !context || !master || context.state !== 'running' || !name) return undefined;
    const time = Math.max(context.currentTime + 0.008, target ?? context.currentTime + 0.025);
    const lane = context.createGain();
    lane.gain.value = mix.cue;
    lane.connect(master);
    playCue(context, lane, noise, name, time);
    let timer;
    function cancel() {
      if (!cueLanes.delete(cancel)) return;
      clearTimeout(timer);
      lane.disconnect();
    }
    cueLanes.add(cancel);
    timer = setTimeout(cancel, (time - context.currentTime + 1.8) * 1000);
    return cancel;
  }

  function refresh(cue, preserveQueued = false) {
    const request = ++revision;
    if (!preserveQueued) for (const cancel of cueLanes) cancel();
    if (!enabled || document.hidden) {
      if (master) fade(master, 0, 0.012);
      stopLoop(0.045);
      return;
    }
    void update(request, cue).catch(() => {
      if (request !== revision) return;
      setEnabled(false);
      refresh();
      notify('Sound couldn’t start. Try the sound button again.');
    });
  }

  async function update(request, cue) {
    if (!context) {
      const Context = window.AudioContext || window.webkitAudioContext;
      context = new Context();
      master = context.createGain();
      master.gain.value = 0;
      master.connect(context.destination);
      noise = noiseBuffer(context);
    }
    if (context.state !== 'running') await context.resume();
    if (request !== revision) return;
    fade(master, 0.78, 0.035);
    const inStory = chapter > 0 && chapter < lastChapter;
    if (!inStory) stopLoop(chapter === lastChapter ? 0.11 : 0.055);
    if (!inStory || loop) {
      queueCue(cue);
      return;
    }

    bufferPromise ??= renderSoundtrack().catch(error => {
      bufferPromise = undefined;
      throw error;
    });
    const buffer = await bufferPromise;
    if (request !== revision || loop) return;
    const source = context.createBufferSource();
    const level = context.createGain();
    const origin = context.currentTime + 0.035;
    source.buffer = buffer;
    source.loop = true;
    level.gain.setValueAtTime(0, origin);
    level.gain.setTargetAtTime(mix.bed, origin, 0.18);
    source.connect(level).connect(master);
    source.addEventListener('ended', () => level.disconnect(), {once:true});
    loop = {source, level, origin};
    source.start(origin);
    queueCue(cue, origin);
    clockChanged();
  }

  button.addEventListener('click', () => {
    setEnabled(!enabled);
    startWithPlay = enabled;
    refresh(chapter === 0 ? 'opening' : chapter === lastChapter ? 'finale' : undefined);
  });
  document.addEventListener('visibilitychange', () => refresh());

  return {
    clock() {
      if (!loop || context.state !== 'running') return undefined;
      return {now: context.currentTime, origin: loop.origin};
    },
    queueCue,
    enter(index, cue, fromPlay, preserveQueued = false) {
      chapter = index;
      if (fromPlay && startWithPlay) setEnabled(true);
      refresh(cue, preserveQueued);
    },
  };
}
