# Save folder selection

The runtime stores account saves at `<save root>/0100AE00096EA000/48574445525F55530000000000000001`. Older folder selection stored an account leaf verbatim, so the filesystem appended the title/user again and created a fresh nested save instead of opening the selected originals.

The picker now recognizes this exact title/user leaf when both `zmha.bin` and `zmhasd.bin` are regular files, and stores its ancestor save root. Existing saved canonical leaf preferences are interpreted the same way at startup without rewriting settings or moving/copying saves. A leaf containing both originals and a mistaken nested fresh copy still resolves to the original root. Other filesystem save-data type routing is unchanged.

## Picking the save file (2026-10-23)

Picking a folder confused players: the title folder, the account folder and the root above it all look like "the save folder", and one level off used to start a new nested save. The startup screen and the Gameplay tab now ask for the save file itself, `zmha.bin` (`hwfs::inspect_save_file`):

- `zmha.bin` + `zmhasd.bin` in the console layout (`<root>/0100AE00096EA000/48574445525F55530000000000000001/`): the save folder switches to `<root>` and the save is used where it is. No copy question: the picked save is the one to play.
- For a pair anywhere else, choose **Use folder directly** to share the original files with an emulator. HWDER stores the exact folder in `direct_save_dir` and uses it for this game's account save. System and device saves still use the configured save root. If the selected files are unavailable at launch, HWDER reports the path and stops.
- Choose **Import** to copy the pair into the configured HWDER save root and use that copy. Files replaced by the import are backed up. In-game changes to either option take effect at the next launch.
- no `zmhasd.bin` next to it, or another file name: refused, nothing changes.

"Use default" switches back to the default save folder: next to hwder.exe on Windows, `$XDG_DATA_HOME/HWDER/save` (else `~/.local/share/HWDER/save`) on Linux. Saved folder preferences from the old picker keep working (below).

## Folder preferences (before 2026-10-23)

Wrong title/user leaves, partial pairs, arbitrary flat exports and ambiguous flat/nested choices are refused by the picker before its writable probe. Select their actual supported save root or a complete recognized account folder; this change does not import arbitrary exports. Existing unsupported preferences are not migrated automatically. An already running game's active root stays fixed, so restart after changing the folder.

Validation: the synthetic `save_folder_selection` CTest covers folder selection and direct account routing (roots, account leaves, title folders, flat and partial folders) against fixtures created under the build directory; it reads no real save.
