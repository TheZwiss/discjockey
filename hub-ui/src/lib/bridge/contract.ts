// Every @bridge method of discjockey/hub/api.py, in contract order. A test compares this list to api.py and to the fake.
// (The plan said 43; the contract since added rekordbox_checked, setup_qobuz_token_help and quit: 46,
// then never_download: 47; limits, limits_what_if and save_limits: 50; the four account setup methods: 54; the three Qobuz-only methods gone: 51;
// mark_warnings_seen: 52; downloads_view: 53; the two Qobuz web-player methods gone: 51; Settings' sign-ins: 57; rollback_tools: +1; app_update: +1; tidy_preview, move_batches, undo_preview, tidy_up, undo_moves: +5;
// the import (library stage 4): watched_folders, check_import_folder, removal_preview, add_watched_folder,
// remove_watched_folder, start_import, answer_same_song, keep_duplicates, supersede_duplicate (replaced by keep_file, V2.5), setup_skip_import: +10;
// the whole-list Favourites save and set_crate_shown (library stage 5, brief saves, no job): +2; undo_upgrade: +1;
// set_read_liked_music and add_liked_music (sources round): +2; set_crates_shown (leftovers C2): +1;
// rekordbox_status and set_auto_upgrade (issue 33 stage C): +2; aiff_plan, convert, rename and make_aiff (stage D): +4;
// missing_files_preview and missing_files (issue 43): +2; select gone with the engine's memory of the window (issue 39 V2.5): -1;
// media_url and setup_check_account gone (no caller), sync_scope and set_sync_scope (issue 39 V2.5b): -2 +2;
// edit_favourites (issue 39 V6.1, the window's Favourites operations): +1;
// job_events (issue 39 E4a, the window's follow of another process's job): +1;
// move_to_trash_preview and move_to_trash (issue 51): +2; import_status (issue 39 V6.11, the import card as data): +1;
// the whole-list Favourites save gone (issue 39 V6.1, edit_favourites took its place): -1;
// upgrade_preview for the selection panel (issue 39 V6.3, before it was the command line's alone): +1;
// undo_upgrade_preview for Undo's question (issue 39 V6.3, likewise the command line's alone before): +1;
// sync_outlook, what the Sync page's ticks mean (issue 39 V6.7): +1.)
export const CONTRACT_METHODS = [
  // read, any time
  'dashboard', 'sidebar', 'sync_preview', 'refresh', 'stop_refresh', 'job_status', 'job_events', 'library', 'track', 'todo',
  'playlists', 'limits', 'limits_what_if', 'runs', 'run', 'spectrum', 'setup_status',
  'rekordbox_status',
  // what Make all, a selection's Convert and the CDJ group's Convert all would do (issue 33 stage D)
  'aiff_plan',
  'tidy_preview', 'move_batches', 'undo_preview', 'watched_folders', 'import_status', 'check_import_folder', 'removal_preview',
  // what Download again or Don't want it would do for songs whose file is missing (issue 43)
  'missing_files_preview',
  // what Move to Trash would do for songs whose file is there (issue 51)
  'move_to_trash_preview',
  // what an upgrade of a selection would do, and what its card says (issue 39 V6.3)
  'upgrade_preview',
  // what Undo would do, and the question it asks (issue 39 V6.3)
  'undo_upgrade_preview',
  // what the ticked songs of a Sync plan mean before Start (issue 39 V6.7)
  'sync_outlook',
  // brief saves (no job): Favourites and the crate switches
  'edit_favourites', 'set_crate_shown', 'set_crates_shown',
  // read with network
  'search_candidates', 'preview', 'add_playlist', 'preview_playlist_change',
  // write jobs
  'start_sync', 'stop', 'save_playlists', 'save_limits', 'mark_warnings_seen', 'hide', 'never_download', 'add_bought_file',
  'use_candidate', 'use_link', 'reject_current', 'rekordbox_checked', 'upgrade', 'upgrade_all', 'undo_upgrade',
  'batch_resume', 'batch_undo', 'convert', 'rename', 'make_aiff', 'rescan_library',
  'missing_files', 'move_to_trash',
  'tidy_up', 'undo_moves',
  'add_watched_folder', 'remove_watched_folder', 'start_import', 'answer_same_song', 'keep_duplicates',
  'keep_file',
  // Liked music (sources round): Settings' choice and "Add Liked music to Playlists"
  'set_read_liked_music', 'add_liked_music',
  // Auto-upgrade (issue 33 stage C): Settings' and Setup's switch
  'set_auto_upgrade',
  // the Sync scope (issue 39 V2.5b): a read and a settings job; the browser column's and the Sync panel's switches
  'sync_scope', 'set_sync_scope',
  // other
  'show_in_finder', 'reveal', 'open_report', 'open_external', 'app_update', 'quit',
  // setup
  'setup_check_tools', 'setup_save_client_id', 'setup_spotify_login', 'setup_qobuz_login',
  'open_licenses', 'update_tools', 'rollback_tools',
  'setup_skip_qobuz', 'setup_skip_spotify', 'setup_skip_import', 'setup_account', 'setup_forget_account',
  // settings
  'downloads_view', 'find_logins', 'account_sign_in', 'stop_sign_in', 'open_privacy_settings', 'qobuz_check_login',
  'spotify_sign_out',
  // the music folder
  'pick_folder', 'check_music_folder', 'set_music_folder', 'retry_music_folder',
] as const;
export type ContractMethod = (typeof CONTRACT_METHODS)[number];

/** Methods that answer `no_library` while no music folder is bound (api.py LIBRARY_METHODS; a test compares them). */
export const LIBRARY_METHODS = [
  'dashboard', 'sidebar', 'sync_preview', 'refresh', 'library', 'track', 'todo', 'playlists', 'limits',
  'limits_what_if', 'save_limits', 'mark_warnings_seen', 'runs', 'run', 'spectrum',
  'search_candidates', 'preview', 'add_playlist', 'preview_playlist_change', 'start_sync', 'save_playlists',
  'hide', 'never_download', 'add_bought_file', 'use_candidate', 'use_link', 'reject_current',
  'rekordbox_checked', 'upgrade', 'upgrade_all', 'undo_upgrade', 'batch_resume', 'batch_undo', 'aiff_plan', 'convert',
  'rename', 'make_aiff', 'rescan_library',
  'show_in_finder', 'reveal', 'open_report',
  'tidy_preview', 'move_batches', 'undo_preview', 'tidy_up', 'undo_moves',
  'watched_folders', 'import_status', 'edit_favourites', 'set_crate_shown', 'set_crates_shown', 'check_import_folder', 'removal_preview',
  'add_watched_folder', 'remove_watched_folder', 'start_import', 'answer_same_song', 'keep_duplicates', 'keep_file',
  'add_liked_music', 'missing_files_preview', 'missing_files', 'move_to_trash_preview', 'move_to_trash', 'upgrade_preview',
  'undo_upgrade_preview', 'sync_outlook',
] as const satisfies readonly ContractMethod[];

/**
 * The methods that change something: the catalogue's kinds J, J-control and B (discjockey/cli/housekeeping.py `WRITES`),
 * in contract order. The `flows` rule of the logic checker (scripts/logic/flows.mjs) counts the calls of these, so one
 * user action calls at most one of them; tests/test_hub_catalog.py compares this list to the catalogue.
 */
export const WRITE_METHODS = [
  'refresh', 'stop_refresh', 'edit_favourites', 'set_crate_shown', 'set_crates_shown', 'start_sync', 'stop',
  'save_playlists', 'save_limits', 'mark_warnings_seen', 'hide', 'never_download', 'add_bought_file',
  'use_candidate', 'use_link', 'reject_current', 'rekordbox_checked', 'upgrade', 'upgrade_all', 'undo_upgrade',
  'batch_resume', 'batch_undo', 'convert', 'rename', 'make_aiff', 'rescan_library', 'missing_files', 'move_to_trash',
  'tidy_up', 'undo_moves', 'add_watched_folder', 'remove_watched_folder', 'start_import', 'answer_same_song',
  'keep_duplicates', 'keep_file', 'set_read_liked_music', 'add_liked_music', 'set_auto_upgrade', 'set_sync_scope',
  'setup_save_client_id', 'setup_spotify_login', 'setup_qobuz_login', 'update_tools', 'rollback_tools',
  'setup_skip_qobuz', 'setup_skip_spotify', 'setup_skip_import', 'setup_account', 'setup_forget_account',
  'account_sign_in', 'stop_sign_in', 'qobuz_check_login', 'spotify_sign_out', 'set_music_folder',
] as const satisfies readonly ContractMethod[];

/**
 * The methods that are neither a read nor a write: the catalogue's kind W (discjockey/hub/catalog.py `WINDOW_ONLY`:
 * no command), in contract order. A shot's declared `reads` (scripts/shots-reads.mjs, scripts/logic/reads.mjs) leave
 * them out, so `reads` are exactly the catalogue's R and RJ methods; tests/test_hub_catalog.py compares this list to the
 * catalogue. Nothing in the app imports it.
 */
export const WINDOW_ONLY_METHODS = ['quit', 'pick_folder', 'retry_music_folder'] as const satisfies readonly ContractMethod[];
