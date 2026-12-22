// "Upgrade automatically when I sync" (issue 33 stage C, plan §3 and §6): the words Settings' Upgrades panel and
// Setup's Downloads card share, and the one rule both need. The switch shows what setup_status says (`auto_upgrade`,
// on by default); it saves at once (set_auto_upgrade, run by the caller) and shows the value being saved until the job
// ends. Pure: no bridge here.

export const AUTO_UPGRADE_LABEL = 'Upgrade automatically when I sync';
/** Settings' switch row, second line (design §8). */
export const AUTO_UPGRADE_SUB = 'Same-edit upgrades replace your files at the end of a sync while rekordbox is closed; '
  + 'cues stay, and you can undo each one. Also the ones waiting now.';
/** Setup's switch row, second line (design §8). */
export const AUTO_UPGRADE_SETUP_SUB = 'When a lossless version is the same recording, the sync puts it in place of your '
  + 'file; your cues stay. Only while rekordbox is closed; your old file goes to Superseded/.';
/** The ⓘ behind Settings' switch (plan §3). */
export const AUTO_UPGRADE_TIP = 'Only upgrades that are the same recording as your file, measured to the sample; a '
  + 'different edit always waits for your choice. Each sync\'s upgrades are one batch, with a backup of rekordbox\'s '
  + 'library first. Undo one track or all of them in To-do.';

/** What the switch shows: the value being saved while a save runs, else the saved one (`setup_status`' `auto_upgrade`:
 *  a bool, on by default). */
export const shownAutoUpgrade = (saved: boolean, pending: boolean | null): boolean => pending ?? saved;
