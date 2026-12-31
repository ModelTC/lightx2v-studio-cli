# CLI release checklist

Applies to the 0.3.7 candidate, prepared 2026-12-31. This is a release procedure, not proof of publication. Preserve unrelated local work when preparing the release commit.

## Bundled Skills for 0.3.7

- Edit both Skills in `ModelTC/LightX2V-Skills`. Record the reviewed source revision with the release. From that checkout run `python -I -B tests/lightx2v_use/export_cli.py NEW_DIRECTORY`. Compare with this CLI's `skills/`, replace the generated release snapshot in a clean worktree and run `python -I -B tests/lightx2v_use/export_cli.py --check PATH_TO_CLI/skills`. Never edit a generated Skill by hand.
- Verify `bundle.json` and all listed files in the sdist, rebuilt wheel and both installed directories. Retest direct pip and pipx, a 0.3.6 Canvas-only upgrade, conflict protection and rollback on a failed second replacement. Keep `skill install --json` compatible with the original Canvas fields.
- Offer Studio 0.3.0-rc.3 before publishing CLI 0.3.7. Check both installation orders in disposable Codex profiles, including `$lightx2v-use` after plugin removal. Check the creation Skill named `lightx2v-use` is available for implicit selection with just the CLI, with both installed and after plugin removal. The plugin registers `studio-entry` and must not add a second `lightx2v-use`.
- **Feishu not synchronized** for 2026-12-31-r2. The full draft is `README.zh-CN.md`. Reopen the cloud copy and verify chapters 2, 3 and 10 when authorized.

## Before publication

- Keep `pyproject.toml` and `lightx2v/__init__.py` versions identical; bump both for the next public version. A replacement development wheel with the same version needs `pip install --force-reinstall`.
- Run the entire CLI suite with simulated HTTP/models, then build wheel and sdist from the exact reviewed source. Do not include credentials, `.env`, `.local`, saved auth, operation journals or private media.
- Install the wheel into an empty virtual environment. From outside the source checkout, run `pip check`, `lightx2v --version`, `login --help`, `canvas --help`, and the CLI tests. Verify model/Canvas/JSON update notices on stderr, clean stdout, throttling, and no automatic upgrade/retry.
- Exercise browser login/headless/resume with a dedicated test account on the intended server. Mock tests do not establish real account authorization. Confirm installation and update on supported OSes; flag untested Windows/macOS rather than claiming cross-platform acceptance.
- Verify the original installer/update source selects the released code. The current installer installs GitHub main, not a release tag or PyPI; publishing a tag or wheel alone does not make `lightx2v update` install it. Merge reviewed release code into that source before advertising it, or intentionally change and verify the install source first.
- Update Chinese README, English/install docs, bundled Skill and Feishu tutorial together. Reopen Feishu after saving. Pending Feishu access is a release task, not a successful sync.
- Record source identity, artifact SHA-256, actual checks, known limitations and the previous server policy. Do not run paid generation as a connection test.

## Publication order

1. Publish the reviewed source/artifacts to the declared installation source under explicit publication authorization.
2. On a clean machine, install through that public source and check the resulting version/help. Verify `lightx2v update` using a disposable old installation; keep user configuration and operation identities intact.
3. Only after that succeeds, update Deploy's `lightx2v_deploy/configs/cli_client.json` (`latest_version`). Preserve `minimum_version` unless actual compatibility testing justifies changing it; the minimum is not simply the latest version.
4. Deploy/restart the affected API instances: the policy is loaded at startup. This policy-only change does not require replacing Agent/model Workers or clearing their state.
5. Make a read-only API request, verify `X-LightX2V-CLI-Latest-Version` and minimum headers, and check notices from an older CLI in ordinary, JSON and Canvas modes. Confirm JSON remains independently parseable and notices are throttled. No new-version header before public installation works.
6. Verify the website's declared CLI release/install source and browser authorization. An API header does not update a built frontend's release setting.

## Recovery

If the new release cannot be installed or breaks compatibility, restore the previous server version policy and roll the API policy deployment back; do not erase credentials, operations or artifacts. Tell affected users how to install the known-good version using their original install method. Do not repeatedly auto-upgrade, automatically replay writes or change paid task scope.

## Previous release status

Source preparation and local build/tests are distinct from public publication. Source PR #2 was squash-merged into main at `3b6cfd2`; Chinese/Feishu guide revision 2026-12-11-r5 was synchronized and reopened (evidence below). Clean public install/update, target-service real-account login and Windows/macOS testing still require their own evidence. The server must continue declaring the actually released version until those publication prerequisites are met.

## Bundled Skill PR preparation (2026-12-08)

- Historical policy through CLI 0.3.6 only. The CLI owned `skills/lightx2v-canvas` and the wheel and sdist shipped that source. The install script and `lightx2v update` synchronize it; direct pip/pipx installation needs `lightx2v skill install`. Preserve edited Skill folders instead of silently replacing them.
- Public Skills repository migration, website/API documentation entry changes and real public install/update remain release tasks. Do not advertise the bundled path on main until this PR is merged and installable.
- Verified tutorial revision: 2026-12-08-r1. **Feishu synchronized and reopened on 2026-12-08** at https://my.feishu.cn/wiki/P7e4wqY1uie5kAklYlncbxckn8b. The complete copied text matches the approved revision; native tables and code blocks were preserved. The quick-start and model-parameter tables were checked after cloud reload, including their column widths and wrapping.
- This change is prepared for PR review only. Do not publish a tag, package, release policy or website change as part of the commit.

## Candidate verification (2026-12-08)

- All 111 tests passed from a staged source snapshot and again against its wheel installed in a fresh virtual environment outside the checkout. These are the same cases, not 222 distinct tests.
- Wheel and sdist built successfully, including a wheel rebuilt from the sdist. Bundled Skill and generation reference match their source bytes; private configuration and journals are excluded.
- Offline Skill installation, version output, dependency integrity and Skill validation passed. Real-account authorization, paid generation, public install/update and Windows/macOS acceptance were not exercised in this verification.

Reference migration r2 adds voice/TTS and multi-person S2V guidance only; multi-keyframe expansion and legacy workflow/direct-HTTP guides are excluded. The r2 guide additions are now included in synchronized revision 2026-12-11-r5; the original r1 evidence remains a historical snapshot.

Audio result detection r3: the CLI worktree now selects `output_audio` for audio-only task results. Chinese guide revision r3 and matching English guidance are prepared; 27 focused/adjacent tests and a real WAV download passed. Public package publication remains separate; the r3 instructions are included in synchronized revision 2026-12-11-r5.


- 2026-12-08 pending release: local media quotes now prefer container duration, matching server submission metadata for video with an audio tail. A real FFmpeg regression reproduces the old underquote. The duration explanation is included in synchronized revision 2026-12-11-r5. Verify live quote vs submission before release; source changes are not a published package.


## Pending r4 clone-upload fix

- Candidate source uses audio MIME types for clone reference multipart uploads and normalizes M4A to `audio/mp4`; it does not transcode or alter authentication.
- Verify MP3, WAV and M4A create/save/list/synthesize/download/delete using only QA clones; check other saved clone IDs remain present and originals stay unchanged.
- Include the serialized multipart regression and full CLI suite in the release evidence.
- The r2/r3/r4 guide changes are included in synchronized revision 2026-12-11-r5. Existing clone HTTP endpoints are approved for public documentation and are included in the development OpenAPI; verify the target release serves these paths and current provider/language contracts before declaring documentation complete.


## Tutorial synchronization (2026-12-11, r5)

- Updated the canonical Chinese guide and original Feishu tutorial at https://my.feishu.cn/wiki/P7e4wqY1uie5kAklYlncbxckn8b to `2026-12-11-r5`, applicable CLI version `0.3.4`. Removed internal QA/release diaries from the public tutorial; release prerequisites remain in this checklist. Audio result selection, reference-audio formats, caption delivery and duration quoting are explained in the relevant usage sections.
- Removed a duplicate full r1 tutorial from the Feishu document. After cloud save, reopened and traversed the full document. Normalizing whitespace/zero-width editor markers, its complete 28,120-character text matches the canonical Markdown rendering. Preserved all 10 native tables and 67 native code blocks; checked the opening, table layouts, changed sections and final chapter in the browser.
- The four audio/caption result and text-regeneration command examples parse against the current CLI without sending requests. Existing fenced command examples and Markdown tables are unchanged. This is documentation verification, not real generation or OS acceptance.
- No new tag, PyPI package, release policy or production deployment was made. Public install/update, Windows/macOS and complete generation acceptance remain separate. Video dubbing / Seed Audio PR #3 is still separate.

## Canvas image mentions (2026-12-18)

Guide revision 2026-12-18-r1 documents CLI 0.3.5 and the existing named reference behavior. The Feishu page was saved and reopened. Verified the version line, quick-start table and section 6.2 including the two-source command. Existing installations need the updated bundled Skill.
