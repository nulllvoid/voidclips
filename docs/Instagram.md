# Publish approved Reels to Instagram

Studio uses ChatGPT through Codex for editorial planning. It transcribes, renders and exports locally. The Meta connection is optional and disconnected by default. When disconnected, approval saves a local export. No queued backlog will post when credentials become available.

With a Meta connection, the review dialog identifies the exact revision, caption and public destination before approval. A signed-in Instagram browser session cannot authorize this API connection. See [Meta’s publishing guide](https://developers.facebook.com/documentation/instagram-platform/content-publishing/) for professional account requirements.

## 1. Choose how to send the video

**For a local MP4, use Facebook Login for Business.** Link the Instagram professional account to a Facebook Page you manage. Configure Instagram API with Facebook Login in your Meta app. Obtain a Facebook Page access token with `instagram_basic`, `instagram_content_publish` and `pages_read_engagement`. Meta lists additional permissions for some Business Manager roles in the [publishing requirements](https://developers.facebook.com/documentation/instagram-platform/content-publishing). Use the linked Instagram account's numeric ID, distinct from the Page ID. Set the mode to `facebook`. Studio sends the selected file directly to Meta using its [resumable upload endpoint](https://developers.facebook.com/documentation/instagram-platform/instagram-graph-api/reference/ig-user/media). Each upload uses one request with no automatic retry. Leave the video URL empty.

**For an already hosted MP4, use Instagram Login.** This is the default mode. Obtain an Instagram user access token with `instagram_business_basic` and `instagram_business_content_publish`. Use the `user_id` returned by `/me?fields=user_id,username` in [Meta's getting started guide](https://developers.facebook.com/docs/instagram-platform/instagram-api-with-instagram-login/get-started/). This route needs a direct HTTPS link to the finished Reel. A YouTube watch page, a shared folder, a localhost link or a redirect won't work.

Use an immutable, publicly reachable URL for the exact approved MP4. The host must be reachable over IPv4 on port 443. Studio compares the hosted bytes to the local file before sending the URL to Meta. Leave the file unchanged and available while Meta fetches and processes it. Anyone who has the link may be able to view the file. Studio does not run a public file server.

## 2. Supply credentials at launch

Open PowerShell 7 in the project folder and run the following, replacing the example username (without @) and numeric ID with your own and choosing the appropriate mode. The prompt hides the token and keeps it out of command history.

```powershell
$env:VOIDCLIPS_IG_USERNAME = 'example_creator'
$env:VOIDCLIPS_IG_MODE = 'facebook'
$env:VOIDCLIPS_IG_USER_ID = '123456789012345'
$env:VOIDCLIPS_IG_TOKEN = Read-Host 'Meta access token' -MaskInput
```

Studio requires both the username and numeric ID to match before upload. Keep one account per workspace. If you change accounts, existing approvals require a new review.

Start Studio from that same PowerShell session so it inherits the variables. Close any previously running instance first. The optional `VOIDCLIPS_IG_VERSION` defaults to `v27.0`. Keep tokens out of project files, logs and captions. Once you're finished, close Studio and that terminal or clear the token with `Remove-Item Env:VOIDCLIPS_IG_TOKEN`.

## 3. Review and publish

Play the whole video. Verify subtitles, caption, permissions and any required disclosure. **Approve & publish** saves a versioned export and queues that exact revision. A configured status means the local settings are present. Before upload, Studio verifies the account ID and username, compares up to 25 recent captions, and checks local records. A second file and approval check runs before the final sharing request. Meta processes the video for up to five minutes. The post is shared to the feed and the account’s privacy and remix settings apply.

## If publishing is interrupted

Check your Instagram profile. Only reads can retry automatically. An interrupted queue before submission stays on hold. Once submission might have happened, Studio blocks resubmission. It writes a durable attempt marker in `.studio/publish-receipts` before sharing and keeps a separate `.studio/published` history. Keep both. A matching file, normalized caption or at least 90% overlap of both timelines from the same identified source can block a duplicate. External posts and re-encoded clips with different captions and source IDs may go undetected.

If Meta returned an ID without a link, Studio records the Reel as published. Use **Look up post link** to fetch the URL without submitting again. Use **Save post link** for an independently verified existing post. For an unconfirmed attempt, use the saved container ID and the correct Graph host to check `GET /{container-id}?fields=status_code` in Meta's authorized tools. A `PUBLISHED` status means the Reel went live. Keep the receipt in place while the outcome is unclear. See [Meta’s publishing status guide](https://developers.facebook.com/documentation/instagram-platform/content-publishing).
