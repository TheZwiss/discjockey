// Fake mode only: the registry of the parity cases (tests/fixtures/parity/*.json): the name a case says -> the fake's
// function. tests/test_parity_cases.py holds the Python side of the same names; parity.test.ts runs every case here.
// A later area adds its functions here with its case file.
import { assessment, clearsText, dayLabel, dayTooltip, defaultService, downloadsCount, extraOptions, lastDownload,
  signalLatest, todayLine, verdictSub, verdictTitle, zoneIndex, zoneRange, zoneTone, backlog, compareDays, compareRun,
  serviceStatus, signalsByKind, suggestion } from './limitsWords';
import { overlapCards, playlistInfo, playlistLossless, playlistSetup, playlistTrackMarks } from './playlists';

/* eslint-disable @typescript-eslint/no-explicit-any */
export const PARITY: Record<string, (...args: any[]) => unknown> = {
  zone_index: zoneIndex,
  assessment,
  zone_tone: zoneTone,
  zone_range: zoneRange,
  verdict_title: verdictTitle,
  verdict_sub: verdictSub,
  compare_days: compareDays,
  compare_run: compareRun,
  extra_options: extraOptions,
  today_line: todayLine,
  last_download: lastDownload,
  backlog,
  service_status: serviceStatus,
  default_service: defaultService,
  signals_by_kind: signalsByKind,
  clears_text: clearsText,
  suggestion,
  day_label: dayLabel,
  day_tooltip: dayTooltip,
  signal_latest: signalLatest,
  downloads_count: downloadsCount,
  playlist_info: playlistInfo,
  playlist_setup: playlistSetup,
  playlist_lossless: playlistLossless,
  playlist_track_marks: playlistTrackMarks,
  overlap_cards: overlapCards,
};
