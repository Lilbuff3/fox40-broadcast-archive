# Channel Branding, Show Franchises & Full-Frame VCR OSD Thumbnail System

## 1. Network Brand Architecture

### Channel 1: **Deadstock Tapes** (`@DeadstockTapes`)
* **Core Concept:** *"Deadstock"* is the sneakerhead term for vintage, unworn, fresh-in-the-box grails. Applied to unaired 1970s–2000s broadcast master tapes, it bridges rare hoops/sports history, vintage sneaker heat, and retro local television artifacts without diluting sports playlists.
* **Four Recurring Show Franchises (Playlist-Separated):**
  1. **`B-Roll & Breds`** (`| B-Roll & Breds`) — Uncut NBA legends (1989 Michael Jordan shootaround) and vintage sneaker culture (Dec 2000 Air Jordan XI / XVI Foot Locker mall riot).
  2. **`The Tunnel Tape`** (`| The Tunnel Tape`) — Pre-game arena/stadium tunnel walk-ins, locker room scrums (2002 WCF Kobe Bryant & Shaquille O'Neal vs. Sacramento Kings), and dugout access (1988 World Series A's vs. Dodgers).
  3. **`The Raw Feed`** (`| The Raw Feed`) — Unedited studio control-room feeds and off-air moments before commercial cutaways (1990s FOX NFL Sunday off-air tape with Howie Long & Terry Bradshaw).
  4. **`Channel 40 Retro`** (`| Channel 40 Retro`) — Dedicated retro TV and KTXL station-history playlist hosting the 8 dedicated retro TV reels (`FOX40-0039`–`FOX40-0044` 50th Anniversary Vault, `FOX40-0046` Fox Kids Club, `FOX40-0048` Vintage Station Promos) and station-history segments from the 15 anchor retrospectives (`FOX40-0056`–`FOX40-0066`, `FOX40-0094`–`FOX40-0097`).

### Channel 2: **Unaired Case Files** (`@UnairedCaseFiles`)
* **Core Concept:** Declassified broadcast evidence—unedited crime-scene reels, courtroom masters, SWAT standoffs, cold cases, California megafires, and archival California civic/political history restored to `59.94 fps`.
* **Two Recurring Show Franchises (Playlist-Separated):**
  1. **`Case Files`** (`| Case Files`) — Crime-scene, courtroom, SWAT standoff, cold case, and California disaster episodes.
  2. **`Civic Files`** (`| Civic Files`) — Dedicated California and national political history playlist hosting narrative political reels from `Vault_04_California_and_National_Politics` (`FOX40-0033`–`FOX40-0034` Buttigieg, `FOX40-0036`–`FOX40-0037` Feinstein, `FOX40-0038` 2003 Recall Eve, `FOX40-0050` Pete Wilson, `FOX40-0052`–`FOX40-0053` Jerry Brown 1992). Repetitive rally and interview reels (`FOX40-0067`–`FOX40-0069` Josh Harder and `FOX40-0071`–`FOX40-0090` Newsom recall rallies) remain classified as B-roll and B2B screener inventory linked to `Civic Files` rather than standalone consumer uploads.

---

## 2. Empirical Findings & Design Rules (Adam's Critique)

### Why v1 & v2 Thumbnails Failed
1. **Uncanny / Synthetic Look on 480i Faces:** Stacking `Contrast(1.24) + Color(1.16) + Sharpness(1.40)` onto an already contrast-boosted MP4 frame and zooming `2.2x` into a narrow vertical split-screen half clipped midtone skin highlights on Kobe Bryant and Terry Bradshaw into posterized, plastic-looking regions.
2. **Interlaced Motion-Blend Artifacts:** Picking an action frame blind (`MTV_05` at `ts=38.0s`) caught two colliding NFL players mid-pan across an interlaced field blend.
3. **40/60 Split-Screen & Border Collision:** Using the same vertical divider line across all thumbnails and letting stacked sans-serif text bleed slightly across the center line created visual tension and wasted the darkened left 40% of the canvas.
4. **Corporate Podcast Pill Badges:** Tiny rounded top-left pills (`FEB 1989 • UNSEEN TAPE`) looked like a modern business explainer template and were illegible on mobile.

### The Permanent v3 Full-Frame VCR OSD Standard
1. **One Full-Frame, Native-Gamma Archival Still (`1280x720`):**
   * Ditch split-screens completely.
   * Inspect a multi-timestamp contact sheet (`assets/mockups/contact_sheet_mtv_candidates.jpg` and `contact_sheet_ucf_candidates.jpg`) at native broadcast gamma (`Contrast=1.0`, `Sharpness=1.0`) and pick the single most compelling stationary or low-motion frame.
2. **Top-Left VCR / Betacam SP On-Screen Display (`PLAY ▶` / `TC ...`):**
   * Crisp white monospace OSD text (`Lucida Console` `44pt`) with a hard black drop shadow and a geometric play triangle `▶`.
3. **Bottom-Left 2–3 Word Max Condensed Block Hook:**
   * Heavy condensed block lettering (`Impact` `118pt`) in classic broadcast yellow (`#FFE400`) with a hard black stroke (`6px`) and offset shadow (`+9px, +9px`), tucked into the bottom-left corner so it never blocks the subject or the bottom-right duration badge.
4. **Channel Page & Banner Rules:**
   * **Spell `DEADSTOCK` as one word** across the crest, banner, title, and `@DeadstockTapes` handle.
   * **Zero Banner Logo Redundancy:** Never repeat the circular crest on the left side of the banner directly above YouTube's circular profile avatar.
   * **Front-Load Titles (`<52 chars`):** Put the star player, sneaker, retro TV subject, crime case, or political figure in the first 32 characters and place the exact show franchise (`| B-Roll & Breds`, `| The Tunnel Tape`, `| The Raw Feed`, `| Channel 40 Retro`, `| Case Files`, `| Civic Files`) at the end. All sub-franchise thumbnails follow the same v3 full-frame native-gamma (`Contrast=1.0`) VCR OSD standard with zero split-screens and zero new channel avatars.
