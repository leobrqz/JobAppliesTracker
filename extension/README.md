# JobAppliesTracker Browser Extension (Chrome and Edge)

A private companion for the local [JobAppliesTracker](http://localhost:43821) app. Capture a job posting from the page you are viewing, review possible duplicates, check your profile fit, link a saved resume, fill safe fields after explicit clicks, and mark the application as applied after confirmation.

All extension API requests go only to a strict loopback origin. The pairing token is stored in trusted `chrome.storage.local`; it is never sent to a remote host. There are no external dependencies.

## Requirements

- Chrome 114+ or Microsoft Edge 114+ (Manifest V3).
- JobAppliesTracker running locally with its API at `http://127.0.0.1:43822` by default.

## Install (load unpacked)

### Chrome

1. Open `chrome://extensions`.
2. Turn on Developer mode.
3. Select **Load unpacked** and choose this `extension/` folder.
4. Pin the extension to the toolbar.

### Microsoft Edge

1. Open `edge://extensions`.
2. Turn on Developer mode.
3. Select **Load unpacked** and choose this `extension/` folder.
4. Pin the extension to the toolbar.

## Pair with your local tracker

1. In JobAppliesTracker Settings, create a one-time extension pairing token.
2. Open the extension popup and select **Settings**.
3. Keep the default local API URL, or set the port to match your setup.
4. Paste the token and select **Save** or **Test connection**.

## Use it

- **Capture:** Open a job posting, select **Read this page**, review and edit the extracted details, confirm possible duplicates, and select **Save job**.
- **Profile fit:** Select **Check profile fit** to see the 0-100 score, coverage, matched requirements, and missing evidence.
- **Apply:** Choose a saved resume to link to the application. **Fill this form** opens a page panel where you choose safe profile values and fields to fill. The separate **Attach linked resume** button downloads and places the linked resume in a visible resume upload field. **Mark as applied** requires confirmation.

The extension never submits application forms. Field filling and resume attachment happen only after a click. A job site may upload a file as soon as it is attached; passwords and sensitive fields are skipped.

## Privacy and permissions

- Permissions are limited to `activeTab`, `scripting`, `storage`, and loopback host access for `127.0.0.1`, `localhost`, and `::1` over HTTP or HTTPS.
- Pairing data is stored in trusted extension storage. Older settings are moved from synced storage to local storage, then removed from sync.
- API URLs with credentials, paths, queries, fragments, non-loopback hosts, or redirects are refused.
- Page data is sent only to the configured local API.

## Troubleshooting

- **Could not reach the API:** Start JobAppliesTracker and check the API port in extension Settings.
- **Pairing required:** Create a new token in JobAppliesTracker Settings, paste it in the extension, and save.
- **No response on the page:** Some pages block extension access, including browser store pages and PDFs. Try a normal job posting page.
- **No resume field found:** Make the resume upload field visible on the page and try attaching again.
