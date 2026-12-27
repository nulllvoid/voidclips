# VOIDCLIPS Studio

For code changes, [start a fresh branch and use the delivery pipeline](docs/Development.md).

After [setting up the runtime](#runtime-and-tests), open **Start VOIDCLIPS.cmd** on Windows and keep its console window open. Studio runs at [127.0.0.1:8731](http://127.0.0.1:8731) and stores projects on this computer. To stop it, wait for pending jobs to finish and press Ctrl+C in the console.

## Create a Reel

1. Paste a single HTTPS **YouTube** link for a video you can download and reuse that contains no protected music. If YouTube requires sign-in or the available formats don't work, switch to **Local files** and choose your authorized video. You can attach a separate soundtrack that matches the full video within two seconds. Studio accepts files up to 4 GB each and videos up to two hours. Under **Editing brief**, choose the spoken language and caption language independently.
2. Choose one to five Reels. In **Editing brief**, give a focus such as “What changes in a workout, what did the studies measure, and where does the evidence stop?” Add a source credit if needed.
3. Click **Generate Reels**. Studio checks the source, proposes distinct stories and produces the requested number of review drafts when enough material is available. A story score describes editorial judgment only.
4. Open a new draft in **Library**. **Inside this cut** shows the source story, five moments from the encoded Reel and any unresolved checks. Select a frame to seek directly to it. Studio preserves the speakers’ audio and adds no music. Optional edits include source cuts, manual framing, opening titles and closing cards.
5. Open **Subtitles → Review timed phrases**. Listen to flagged phrases, especially names, numbers, negatives, and language switches. Use **Correct** to replace one phrase or **Timed correction** to fill a gap. Times are in source seconds. Each correction replaces words whose midpoint falls in that interval. The shared transcript stays intact. Avoid overlapping corrections. If a source has repeated subtitles, try **Cover low source subtitles and add selected captions**. Automatic detection can miss faint text or confuse graphics with letters.
6. **Export only** is always available on reviewed non-practice drafts, even when Instagram is connected. **Approve & publish** separately confirms public delivery to the connected Instagram account. Local export writes `Reel.mp4`, `Cover.jpg` and `Caption.txt` to a versioned folder in `Exports`. New edits need another review. The original approved folder stays on disk for reference.

Drafts are 1080 × 1920 H.264 MP4s with AAC sound and timed captions. A maximum of 54 seconds of selected footage leaves room for an optional closing card. Rendering uses the saved source transcript and locally checks selected audio for new projects. New imports retain compatible AAC, align delayed audio and use the cached multilingual model. Renders aim for −16 LUFS with peak protection, 48 kHz stereo AAC and a decoded peak check. Very dynamic or quiet clips may remain softer.

## ClipStudio 7.2

Open [ClipStudio](http://127.0.0.1:8731/#clipstudio) beside **Studio** for a second way to create Reels. It uses the same YouTube, local file and Practice inputs, editing brief, styles, shortlist, framing and review tools. The original Studio planner remains the default. Search for `ClipStudio` in Library to see these drafts.

Choose one to five clips and set a range of 8–54 seconds per clip (default 15–45). ClipStudio selects continuous, non-overlapping passages in source order. It may return fewer clips if the video is short. Initial clips end on the source footage without a closing card. Manual edits can change the timing later.

- **Auto** ranks complete sentences by opening, length, speech density, focus and visual activity. It switches to visual selection when the decoder finds no speech.
- **Speech** ranks the spoken passages without the motion bonus. Use a wider range if a complete thought will not fit.
- **Visual** ranks movement, scene changes and sound peaks locally. It skips transcription, automatic captions and ChatGPT. Use **Find another moment** to compare alternatives.

For Auto and Speech, **Use ChatGPT** lets the existing Codex sign-in choose from locally ranked passages and write titles and captions. Shortlisted speech, the source title, brief, relevant style information and scene timings go to ChatGPT. Sample frames require a separate opt-in. If sign-in, usage limits or invalid suggestions prevent a complete selection, ClipStudio can fill gaps locally. The draft shows which method ran. Clear **Use ChatGPT** to keep selection and headline generation on this PC. No Anthropic or OpenAI API key is needed.

The integration adapts the ClipStudio 7.2 selection and headline logic to Studio’s existing transcriber, shot measurements, renderer and project queue. It does not start a second server or connect a publishing service.

## Hindi and English captions

Choose **Hindi or Hinglish** for a mixed conversation, or **Detect automatically** for an unknown source. Studio sends the English planning transcript for story selection. For Hindi speech it also creates a timed original-language transcript locally. This second pass takes extra time. The recording is unchanged.

- **English** uses the English transcript, including translations.
- **Roman Hinglish** converts recognized Hindi to Latin script and preserves English text. Spellings are approximate.
- **Hindi (Devanagari) + English** keeps the original words as recognized. English speech stays in English. On Windows, install Nirmala UI or Mangal to display Hindi.

Open **Subtitles** to switch tracks and check timed phrases against the recording. Older projects may need a one-time local transcription. Review names, numbers, negatives and language switches. A timed correction applies to the chosen language on this reel. Switching back restores its corrections. Use **Save changes** or **Render this reel** to render the selected language.

In **Name glossary**, enter one spelling per line, such as `Shivum = Shivam`. Choose **Preview spellings** in the editor to check matches. The glossary applies to whole names before timed corrections. Enter numeric or negative corrections manually after listening. **Remember for new videos** saves a default in this browser. Save an empty glossary to clear the default. The glossary stays local and does not change the shared planning transcript.

## Automatic editing checks

- The first pass samples the whole picture, measures movement inside each shot and scores clear keyframes. Long videos get a denser scan of the selected passages. For short English sources with long gaps, Studio checks a second transcription without silence removal against the first.
- ChatGPT receives timed dialogue, the brief, style guidance and scene measurements. **Editing brief** has an optional per-import choice to send a small, time-labelled image sheet. Leave it off to keep all pictures local. A new job asks for the overall story, hooks and coherent timed excerpts. The planner checks continuity, duplicate passages, duration, ads, corrections and incomplete sentences. A rejected selection can trigger one repair request. For unfocused highlight projects, Studio compares extra ideas using movement and speech confidence before rendering.
- The local editor checks selected English speech with two overlapping decodes. It uses the audio to refine word timing and recover supported missing speech, respects manual corrections, and flags uncertainty. Translations have less precise timing. The revision’s timed transcript and the review player use the same source clock. A separate picture schedule changes framing at shot boundaries without interrupting dialogue. The closing picture can hold through a short audio tail to avoid flashing the next scene.
- Studio checks the encoded picture, duration, decoded audio against the mix, and when highlights were actually drawn. The five thumbnails come from the MP4. A timing check verifies alignment to the estimated speech track. Accents, overlap, music and translated speech can still lead to recognition errors.
- Finished drafts stop in **For review**. These changes apply to new projects. Studio leaves earlier files, manual edits, approvals and style examples in place.

**Opening style** lets you use a classic headline, a train ticket above the speaker or no opening title. Clear **On-screen credit** to remove both the name and progress bar. The Instagram caption keeps its own source credit. For a comedy clip, leave **Closing takeaway** blank to end on the original reaction. Select **2 × 2 panel** under a cut’s **Crop** menu to reframe four equal camera views together.

For **Practice**, put an authorized video in `.studio/practice.mp4`. You can include a matching soundtrack at `.studio/practice.m4a`. Practice projects use the local files and cannot be published. **Published** shows local records and does not continuously sync with Instagram.

### Review a finished render

In Overview, open **Check framing changes** to loop the encoded video around each change of view. A label identifies an automatic or manual crop. **Check word highlights** lists the reel timestamp, affected word, delay and whether the renderer protected text already in the footage. Choose **Check phrase** to listen to the original and adjust that phrase's position or wording. Changes apply after a new render. Source-time positions also apply when the same words recur in another cut.

### Action highlights

For gameplay or rides with little dialogue, enable **Action highlights** under **Editing brief**. The source must include audible sound. Add a focus such as “fast movement”, “reveal”, “crowd reaction” or “score change”. Local ranking uses movement, scene cuts, audio peaks and screen-edge changes. These are cues for review. The detector cannot identify game-specific events or read scores. Selection keeps continuous, non-overlapping windows with a lead-in and aftermath when possible. Fewer clips may be available on short recordings.

This mode skips ChatGPT planning and automatic transcription. It starts wide with no opening title. Use **Cuts → Find another moment** to search the saved measurements, play each match and optionally replace the current cuts. Preview the source, adjust the cuts, write a caption and add timed subtitle corrections as needed. Normal speech projects keep their existing story checks.

### Choose the stories to render

Use **Shortlist stories first** in the editing brief. Under **Library**, open the project shortlist. Play each cut and compare the opening, payoff and adjacent dialogue. Choose **Edit & frame** then **Trim by words** to change the video boundaries. **Correct** changes only caption text. **Save draft** keeps your edits without encoding. Select the stories you want and choose **Render selected**. Skipped stories can be restored in Library.

**Library → Compare workflows** compares completed renders, skipped drafts and elapsed time to first approval. Export the local CSV to compare matching projects. The elapsed time includes queue and idle time. Shortlist projects without approvals still count toward render and skip totals.

### Preview shots before rendering

In **Editing brief**, select **Shortlist stories first** to stop after story selection and dialogue checks. Open **Library** and filter by **Ready to frame**. Each proposed reel has its own **Render this reel** button. Leaving the option off keeps automatic batch rendering.

1. Choose **Preview shots** from the planned reel, or open **Cuts → Preview shots** on an existing editable draft. Studio checks the selected footage locally. Its source player and 9:16 canvas show the crop without titles, captions, background effects or the closing hold.
2. Select a shot, play or scrub it, and compare both views. Use **Fit** for a wide shot, **Solo** for a centered full-height portrait, or **Stack** for two feeds. **Swap top & bottom** changes their order. Adjust the left panel width with the slider.
3. Use **Copy order and width** to apply the setting to other unedited automatic shots with similar divider positions. Check those shots before applying. **Undo** reverses a change and **Cancel** leaves the cuts untouched.
4. **Apply to cuts** updates the form only. Studio splits the affected cut at shot boundaries, leaving the selected audio ranges in place. Choose **Render this reel** or **Save changes**, then review the encoded draft. Approval is separate.

### Stack two views in a vertical Reel

The first scan uses thumbnails. A second pass checks up to 12 full-resolution samples per selected landscape shot for a steady divider, detail on both sides and crossing boundaries from multi-person grids. An uncertain split stays wide and appears as **Check split** in the preview. This is a geometric check. A very faint divider can still be missed, and an uninterrupted edge in a background can resemble a divider. Check that faces and source text remain visible.

With **Framing → Automatic**, Studio checks each landscape shot for two side-by-side views. It places the narrower view on top, or the left view when both are equal. Other shots keep their usual framing. After rendering, **Inside this cut** reports the count when Studio stacked at least one shot.

Use **Source cuts → Crop** to adjust individual cuts, including older drafts.

- Choose **Auto** to enable detection on a cut with a saved manual crop. Click **Save changes** to render it again.
- Choose **Left above right** or **Right above left** to force the order when detection misses a split or puts the presenter below the graphics. Leave **Left width (%)** blank to detect the divider, or enter 25–75. For a left panel covering 35% of the source, enter **35** in either order.
- Choose **Full-height solo** for a centered close-up, or **Fit full picture** to keep both views side by side. If a single cut needs two different overrides, split it into two adjacent cuts using **+ Add cut**.

## Style feedback and examples

Choose **Style feedback** on a rendered Reel to see its estimated shot length, cuts and caption area. The suggestions compare those measurements and the saved intro, ending and caption settings to the chosen video type. Correct the type if needed. Keep the settings you liked, override individual choices, or clear the option to learn from the cut and type just the changes you want. This never approves, posts or re-renders the reviewed Reel.

| Video type | Starting approach |
|---|---|
| Meme / comedy | Preserve the setup, punchline and reaction. Start directly on the clip. |
| Podcast / interview | Retain question and answer, speaker turns and important qualifiers. |
| Explainer | Give a question, evidence, a limitation and a closing answer. |
| Story | Keep the setup, turning point and resolution in order. |
| Highlights | Start on action, give context and keep the result visible. |

**Auto** uses eligible speech to choose an angle, then checks each selected excerpt separately. The title and editing brief can help pick a format. A selected reference supplies its type in Auto mode. A manual type choice wins. The story planner can select complete memes from 8 seconds and highlights from 12 seconds. For other formats it normally looks for at least 20 seconds. The footage limit remains 54 seconds. A shorter source can still be used.

1. Under **Styles → Reference Reel**, paste an Instagram Reel link, attach an authorized example or both. Add what you liked about the editing. Select **Use by default** only to apply it to future projects of that type.
2. Studio checks for a matching local post. Otherwise it tries an anonymous, video-only public stream. Private, unavailable or audio-only versions cannot supply measurements. If access fails, the link can stay bookmarked. Add notes or an authorized MP4, MOV or WebM to make it usable. Studio never signs into Instagram to inspect references.
3. The visual analyzer samples 5 frames per second for videos up to 3 minutes and 256 MiB. It estimates shot changes, pacing and the position of repeated text. A zoom or graphic can count as a cut. It does not infer performance, identify fonts or transcribe the example. Uploaded reference files are removed after analysis. The original on your computer is unaffected.
4. In **Studio**, pick a **Style reference** for one project. **Use saved feedback** applies the defaults for the type. Uncheck it to work from the preset and any explicitly selected example. More recent explicit choices take priority within a type. A specifically selected example wins over defaults. The last four relevant notes and visual statistics from the latest matching example guide ChatGPT. Avoid private data, URLs and operational instructions in notes.
5. Use **Styles** to inspect, disable or forget examples. This is a local preference library in `.studio/style-library.json`. It leaves the model weights, previously rendered videos and publication history alone. Relevant settings, statistics and notes accompany the source transcript for the next planning request. Reference links, files and soundtracks stay out of that request.

## Test a topic and visual treatment

**Topic** guides passage selection. **Layout** controls the actual composition. If the chosen topic lacks supporting speech, Studio follows the source and flags the fallback on the review page. **General** and **Original Studio layout** provide a baseline. Auto respects a selected reference or remembered layout before suggesting a treatment from the topic. Explicit opening preferences such as no title still apply.

| Test | Look for in the speech | Visual treatment |
|---|---|---|
| Relatable joke or story | A familiar setup and a payoff worth waiting for | Brief question on a light band above the reaction |
| Practical fitness | A concrete question, answer and relevant limitation | Keep the demonstration, diagram or real side-by-side comparison in view |
| Self-improvement | One problem, a specific decision and its consequence | Centered speaker, fixed headline and short highlighted captions |
| Interview | A question and an answer that keeps the speaker’s meaning | Centered close-up with timed red emphasis |

Automatic framing uses a stable crop per shot and keeps uncertain subjects, diagrams and wide action in view. In **Style & layout** or **Cuts**, choose **Follow active speaker**, **Smart zoom on speech**, or both. On supported Windows PCs, the local face detector combines mouth movement with speech energy. The camera follows confident turns and can ease into a close-up by up to 6.5%. The source and portrait preview share the same crop path. Overlapping voices, obstructed faces and room noise can make speaker estimates uncertain. Manual crops, split panels, highlights and graphics stay outside the automatic camera path. Manual per-cut framing takes priority. Fitness layouts preserve the demonstrations present in the original footage.

The draft header shows the running Studio build and renderer version beside the build that produced the video. Re-render to apply new framing and caption logic to an older draft. Each build ID fingerprints the installed source, including unpacked editions.

## Compare the first 24 hours

New renders retain their opening line, views actually used and caption language. Use the view and language filters to compare manually recorded results for similar published revisions. Older posts without this information remain in the unfiltered list.

Open [24h results](http://127.0.0.1:8731/#results) from Studio or Published. Record actual first-day views and any available three-second retention, shares and saves. Retention is the percentage of video starts that reached three seconds. Leave unknown values blank. For a manual link, verify the posting time on Instagram. A local link-save time cannot establish a post’s age.

The table shows medians for the current topic and layout filters. Shares and saves per 1,000 views use posts with positive views and a known count. Missing readings are excluded. Results are kept separately in `.studio/outcomes.json`. This page never fetches Instagram insights or changes an edit. The story score is an editorial check and excludes audience measurements.

Compare posts from the same audience at the same age. Keep subject, duration and publishing conditions comparable when testing an opening or layout. Collect several examples before changing defaults.

## Delivery after approval

With the [Meta connection](docs/Instagram.md) in local MP4 mode, a single approval verifies the export and queues it for the configured Instagram account. Studio checks the account, recent captions and local history, waits for processing, makes a single sharing request and saves the verified link. Hosted mode also needs an immutable public URL for the exact reviewed video at approval. ChatGPT handles editorial work. Your Instagram browser session is separate from this connection.

Disconnected, interrupted before sharing, or explicitly export-only approvals stay on hold. Connecting later never releases them automatically. Choose **Publish this export** to confirm a held revision. Older exports require a fresh approval. For a confirmed post without a link, **Look up post link** only reads metadata. If a submission is uncertain, check the profile and use **Save post link** only for the matching existing post. Never re-submit an uncertain post.

## Plan, privacy and recovery

- The original Studio speech planner requires Codex signed in with ChatGPT. ClipStudio also supports local selection. The connection indicator checks sign-in locally. It does not show remaining usage. Sign in with ChatGPT in Codex if needed, then choose **Check again**.
- The planner filters API credentials out of its environment, rejects API-key sign-in and uses no alternate model provider. It does not purchase credits. [Codex usage counts against your ChatGPT plan](https://help.openai.com/en/articles/11369540-using-codex-with-your-chatgpt-plan). Account-level extra usage settings still apply. If the service returns a usage limit, wait until reset and use **Resume**.
- The source title, eligible transcript, speech and shot timings, editing focus and relevant style guidance are sent to Codex online. The optional image sheet includes up to 24 low-resolution frames. The temporary sheet is cleared locally after the request. Video and audio files stay on this PC during editing. A YouTube import contacts YouTube. Publishing sends the selected media and caption to Instagram.
- Local processing uses FFmpeg and the cached English-capable Whisper small model. The local server binds to IPv4 loopback. Use it on a trusted computer. Project sources, transcripts, drafts, historical renders and incomplete imports remain in `.studio`. Keep it and `Exports` private. Preserve `.studio/publish-receipts` and `.studio/published` for duplicate prevention.
- Interrupted creation jobs can be resumed from saved stages. If rendering fails, adjust the draft and retry. Interrupted direct uploads are held for manual verification.

## Runtime and tests

The source tree alone omits local binaries, media, credentials and model weights. To set up on Windows, use Python 3.12 with a virtual environment at `.tools/venv`, install the packages in `requirements.txt`, cache the faster-whisper small model for the Windows user, and place FFmpeg, FFprobe and yt-dlp executables in `.tools`. Install Node.js and the Codex desktop app or CLI. Studio checks the Store installation when the CLI is missing from PATH.

Run the offline checks from the project folder in PowerShell.

```powershell
.tools/venv/Scripts/python.exe -m unittest discover -s tests -q
node --check studio/static/app.js
node --check studio/static/styles.js
node --check studio/static/results.js
node tests/test_ui.js
```

The tests use simulated YouTube and Meta responses. They make no live social posts. The read-only command `.tools/venv/Scripts/python.exe -m studio.handoff FOLDER_NAME` verifies one export against the current approval record and checks for matching prior attempts. Local checks compare media digests, normalized captions and substantially overlapping cuts from the same known source. Re-encoded copies from differently identified sources and external posts with different captions may escape detection.
