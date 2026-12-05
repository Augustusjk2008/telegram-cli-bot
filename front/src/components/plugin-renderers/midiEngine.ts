import processorUrl from "spessasynth_lib/dist/spessasynth_processor.min.js?url";
import { MIDIData, Sequencer, WorkletSynthesizer } from "spessasynth_lib";
import { withPublicBase } from "../../utils/publicBase";

const SOUND_FONT_PATH = "/assets/soundfonts/GeneralUserGS.sf3";

export type MidiEngine = {
  currentTime(): number;
  isPlaying(): boolean;
  play(fromSeconds?: number): void;
  pause(): void;
  seek(seconds: number): void;
  dispose(): void;
};

let soundFontRequest: Promise<ArrayBuffer> | null = null;

function loadSoundFont(): Promise<ArrayBuffer> {
  if (!soundFontRequest) {
    const request = fetch(withPublicBase(SOUND_FONT_PATH)).then(async (response) => {
      if (!response.ok) {
        throw new Error(`音色库加载失败（HTTP ${response.status}）`);
      }
      return response.arrayBuffer();
    });
    soundFontRequest = request;
    request.catch(() => {
      if (soundFontRequest === request) {
        soundFontRequest = null;
      }
    });
  }
  return soundFontRequest;
}

/** Parses the file on the main thread so the duration is known before the synthesizer loads. */
export function readMidiDuration(midiBytes: ArrayBuffer, fileName: string): number {
  return MIDIData.fromArrayBuffer(midiBytes, fileName).duration;
}

/**
 * Starts the Web Audio graph synchronously so it is created inside the caller's user gesture,
 * then loads the bundled SoundFont and the sequence.
 */
export async function createMidiEngine(
  midiBytes: ArrayBuffer,
  fileName: string,
  onEnded: () => void,
): Promise<MidiEngine> {
  const context = new AudioContext();
  const resumed = context.resume();
  let synth: WorkletSynthesizer | null = null;
  try {
    const [soundFont] = await Promise.all([
      loadSoundFont(),
      context.audioWorklet.addModule(processorUrl),
      resumed,
    ]);
    synth = new WorkletSynthesizer(context);
    // addSoundBank transfers the buffer to the worklet, so keep the cached copy intact.
    await synth.soundBankManager.addSoundBank(soundFont.slice(0), "main");
    await synth.isReady;
    synth.connect(context.destination);

    const sequencer = new Sequencer(synth);
    await new Promise<void>((resolve, reject) => {
      sequencer.eventHandler.addEvent("songChange", "orbit-midi-load", () => resolve());
      sequencer.eventHandler.addEvent("midiError", "orbit-midi-load", (error) => reject(error));
      sequencer.loadNewSongList([{ binary: midiBytes.slice(0), fileName }]);
    });
    sequencer.eventHandler.addEvent("songEnded", "orbit-midi-ended", () => onEnded());

    const activeSynth = synth;
    let disposed = false;
    return {
      currentTime: () => sequencer.currentTime,
      isPlaying: () => !sequencer.paused,
      play(fromSeconds) {
        if (fromSeconds !== undefined) {
          sequencer.currentTime = fromSeconds;
        }
        void context.resume();
        sequencer.play();
      },
      pause: () => sequencer.pause(),
      seek(seconds) {
        sequencer.currentTime = seconds;
      },
      dispose() {
        if (disposed) {
          return;
        }
        disposed = true;
        sequencer.pause();
        activeSynth.destroy();
        void context.close();
      },
    };
  } catch (error) {
    synth?.destroy();
    void context.close();
    throw error;
  }
}
