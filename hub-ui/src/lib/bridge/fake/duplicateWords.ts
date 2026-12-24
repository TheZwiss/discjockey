// Fake mode only: what a file of a duplicate group is called and what the group's buttons say, as discjockey/words.py
// says them: the window's own functions, moved here.
import type { FileSide } from '../types';

const FORMATS: Record<string, string> = { aiff: 'AIFF', aif: 'AIFF', wav: 'WAV', flac: 'FLAC', mp3: 'MP3', ogg: 'OGG',
  opus: 'Opus' };

/** `words.file_format` */
export function fileFormat(path: string): string {
  const ext = /[^/]\.([^./]+)$/.exec(path)?.[1] ?? '';
  return FORMATS[ext.toLowerCase()] ?? ext.toUpperCase();
}

/** The names `views.file_side` reads from a path. */
export function fileNames(path: string): Pick<FileSide, 'name' | 'folder_text' | 'format_text'> {
  const parts = path.split('/').filter(Boolean);
  return { name: parts.at(-1) ?? '', folder_text: parts.at(-2) ?? '', format_text: fileFormat(path) };
}

type Side = Pick<FileSide, 'file_id' | 'format_text' | 'quality' | 'quality_label' | 'sound_checked' | 'folder_text'>;
const FOLDER_IN_KEEP = 16;

/** `words._keep_quality` */
function keepQuality(f: Side): string {
  if (f.quality === 'lossless') return 'lossless';
  if (f.quality === 'fake') return 'fake lossless';
  return f.quality_label === 'LOSSY' ? 'lossy' : f.quality_label;
}

/** `words.keep_file_text` */
export function keepFileText(file: Side, files: Side[]): string {
  const others = files.filter((x) => x.file_id !== file.file_id);
  const alone = (key: keyof Side) => others.every((x) => x[key] !== file[key]);
  if (file.format_text && alone('format_text')) return `Keep the ${file.format_text}`;
  const quality = keepQuality(file);
  // "lossy" tells a file apart only from files that are not lossy at all
  // a quality tells nothing apart while one of the files' sound isn't checked
  if (files.every((x) => x.sound_checked) && others.every((x) => keepQuality(x) !== quality)
    && (quality !== 'lossy' || others.every((x) => x.quality === 'lossless' || x.quality === 'fake'))) {
    return `Keep the ${quality} file`;
  }
  if (file.folder_text && file.folder_text.length <= FOLDER_IN_KEEP && alone('folder_text')) {
    return `Keep the one in ${file.folder_text}`;
  }
  return 'Keep this file';
}

/** `words.no_winner_hint_text`: "Same quality and format." only when that is true of every file, its sound checked. */
export function noWinnerHintText(files: Pick<FileSide, 'format_text' | 'quality_label' | 'sound_checked'>[]): string {
  const same = files.every((f) => f.sound_checked)
    && new Set(files.map((f) => JSON.stringify([f.format_text, f.quality_label]))).size === 1;
  return `${same ? 'Same quality and format.' : 'No file is clearly the better one.'} Keep the one in the folder rekordbox uses.`;
}

/** `words.keep_all_text`, `.keep_all_hint_text` */
export const keepAllWords = (n: number): { keep_all_text: string; keep_all_hint_text: string } =>
  ({ keep_all_text: n > 2 ? 'Keep all' : 'Keep both', keep_all_hint_text: `${n > 2 ? 'All' : 'Both'} stay; this to-do goes away` });
