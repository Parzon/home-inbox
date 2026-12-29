# The four Shortcuts

Step by step, for a person with an iPhone. It takes about half an hour. Nothing here was tried on a device by the author of this page: names of buttons can differ a little between iOS versions (written for iOS 27).

| Shortcut | What it does | How you start it |
|---|---|---|
| **Send to Server** | Files a link, text, picture or file | Share button in any app |
| **Voice Note** | Records and sends | Action Button |
| **Ask Home** | You ask, the server answers aloud | "Hey Siri, ask home" |
| **Good Morning** | Reads the day aloud | By itself when your alarm stops |

## Before you begin
1. On the server: `python -m home_inbox new-token --config PATH`. Copy the one line it prints. It is shown once.
2. In `inbox.toml`, put the machine's name into `extra_hosts`, for example `["my-server.my-network.ts.net"]`, and restart the service.
3. On the iPhone, Tailscale is installed and connected. Open `https://my-server.my-network.ts.net/health` in Safari, once on Wi-Fi and once on mobile data. You see `ok`. **Do not go on before both work.** If the page does not open although Tailscale says connected: remove apps that change DNS, turn off iCloud Private Relay, and try again.

In the steps below, `ADDRESS` is `https://my-server.my-network.ts.net` with your machine's name, and `TOKEN` is the line from step 1.

**Three rules**
- **Never share these Shortcuts** and never send a screenshot of them: the token is inside in plain text.
- **Run each one by hand once** and choose **Always Allow** at every question. A run in the background cannot ask, it just fails.
- "Get Contents of URL" waits for the reply. The server answers within a second, and to a question within 20 seconds, so a longer wait means the connection is the problem.

### The part they all have in common
Whenever a step says **Call the server**, add the action **Get Contents of URL**, tap the arrow to open it, and set:
- URL: as given in the step
- Method: as given in the step
- Headers: **Add new header**. Key `Authorization`, text `Bearer TOKEN` (the word Bearer, one space, then your token)

Build the first one completely and test it. Then hold your finger on the finished action to copy it into the others, so the token is typed once.

## 1. Send to Server
1. Shortcuts app, **+**. Name it `Send to Server`.
2. Tap the **i** (details) and turn on **Show in Share Sheet**. Close the details.
3. At the top it now says "Receive ... from Share Sheet". Tap the list of types and leave on only **URLs, Safari web pages, Text, Images, Files, PDFs**. Set **If there's no input** to **Get Clipboard**.
4. Add **Get Type** of **Shortcut Input**. Its result is a word such as `URL`, `Safari web page`, `Text`, `Rich text`, `Image`, `PDF`.
5. Add **If**: `Type` **contains** `URL`. Tap **Add Condition**, choose **Any**, and add `Type` **contains** `web page`. Under it:
   - **Get URLs from Input** (Shortcut Input), then **Get Item from List**: **First Item**.
   - **Call the server**: URL `ADDRESS/in/link`, method **POST**, Request Body **JSON**. Add a **Text** field with the key `url` and the value **Item from List**.
   - If you want titles in the reading list, add a second **Text** field with the key `name` and the value **Shortcut Input**, tapped once more and set to **Name**.
6. In **Otherwise**, add another **If**: `Type` **contains** `Text`. Under it:
   - **Call the server**: URL `ADDRESS/in/text`, method **POST**, Request Body **JSON**. One **Text** field, key `text`, value **Shortcut Input**.
7. In its **Otherwise**, add another **If**: `Type` **contains** `Image`. Under it:
   - **Convert Image** (Shortcut Input) to **JPEG**. Without it you get HEIC files, which many programs on Linux cannot open. Turn off **Preserve Metadata** if the place where a photo was taken should not be sent.
   - **Call the server**: URL `ADDRESS/in/image`, method **POST**, Request Body **File**, File: **Converted Image**.
8. In its **Otherwise**:
   - **URL Encode** the **Name** of **Shortcut Input** (tap the variable once more to choose Name).
   - **Call the server**: URL `ADDRESS/in/file?name=` followed by the variable **URL Encoded Text**, method **POST**, Request Body **File**, File: **Shortcut Input**.
9. After the last **End If**, add **Get Dictionary Value**: value for key `id` in **If Result**.
10. Add **Show Notification**: `Saved` and the variable **Dictionary Value**. An empty value means it was **not** saved.
11. Test: share a web page from Safari, a photo, and a PDF from Files. Each notification has an id such as `20261229-003000-0123456789ab`. Sharing the same thing again shows the same id: that is right.

To sort by word, share or type text that begins with `idea:` or `read:`.

*Traps.* The body for a picture must be **File**, not **Form**: a form wraps the picture in text and the server would store the wrapping too. Several pictures at once: choose one at a time, or put steps 4 to 10 inside **Repeat with Each** and use **Repeat Item** in place of **Shortcut Input**.

## 2. Voice Note
1. **+**, name it `Voice Note`.
2. Add **Record Audio**. Tap the arrow: Quality **Normal**, Start Recording **Immediately**, Finish Recording **On Tap**.
3. **Call the server**: URL `ADDRESS/in/audio`, method **POST**, Request Body **File**, File: **Recorded Audio**.
4. **Get Dictionary Value**: value for `id` in **Contents of URL**.
5. **Show Notification**: `Voice note saved` and **Dictionary Value**.
6. Settings, **Action Button**, swipe to **Shortcut**, choose `Voice Note`. (iPhone 15 Pro or later. On others: Settings, Accessibility, Touch, **Back Tap**.)
7. Test it, and allow the microphone and the server's address for ever.

Begin with "Idea", a short pause, and then the idea, and it goes to the idea box once voice notes are transcribed. **For now there is no transcription engine:** the notes are kept safely as "not configured" and are worked on when one is added.

*Traps.* Without a connection the recording is lost with this shortcut, because it is only sent. For something important on the road, put **Save File** (On My iPhone, folder Shortcuts, **Ask Where to Save** off) between steps 2 and 3. If you record other people, ask them first.

## 2b. Meeting
Everybody who can be heard has to agree before you record. Record with Voice Memos (Settings, Apps, Voice Memos, Audio Quality: **Compressed**, or an hour can be too large).
1. **+**, name it `Meeting`, turn on **Show in Share Sheet**, types: only **Media** and **Files**.
2. **Call the server**: URL `ADDRESS/in/recording`, method **POST**, Request Body **File**, File: **Shortcut Input**.
3. **Show Notification**: `Saved. Say: make notes from the last recording.`

The file is in two places on the server: `~/home-inbox/recordings/` and the store of the inbox (`data/items/ID.body`). To delete it for good, delete both.

## 3. Ask Home
1. **+**, name it `Ask Home`. The name is what you say to Siri.
2. Add **Dictate Text**. Stop Listening: **After Pause**. Choose your language.
3. **Call the server**: URL `ADDRESS/ask`, method **POST**, Request Body **JSON**. One **Text** field, key `question`, value **Dictated Text**.
4. **Get Dictionary Value**: value for `id` in **Contents of URL**. Tap the result's name and rename it to `Answer ID`.
5. **Get Dictionary Value**: value for `state` in the **Contents of URL** of step 3.
6. **Get Dictionary Value**: value for `text` in the **Contents of URL** of step 3.
7. **Speak Text**: the **Dictionary Value** of step 6. Turn on **Wait Until Finished**.
8. **If** the **Dictionary Value** of step 5 **is** `thinking`:
   - **Wait** 20 seconds.
   - **Call the server**: URL `ADDRESS/answers/` followed by **Answer ID**, method **GET**.
   - **Get Dictionary Value**: value for `text` in that **Contents of URL**, then **Speak Text**.
9. Test by hand first, then say "Hey Siri, ask home".

*Traps.* When Siri starts it on a locked phone, iOS may want you to unlock first. The model has no calendar and no switches and says so; for the day, use Good Morning. At most two questions are answered at once: after that the reply has no `text`, and nothing is spoken.

## 4. Good Morning
1. **+**, name it `Good Morning`.
2. **Call the server**: URL `ADDRESS/today`, method **GET**.
3. **Speak Text**: **Contents of URL**.
4. Run it by hand once and choose **Always Allow**.
5. In iOS 27, automations live inside a shortcut: open the details, **Automations**, **Add**, **Alarm**, **Is Stopped**, and choose your wake-up alarm. Choose **Run Immediately**, not "Run After Confirmation".
6. Details, **Privacy**, turn on **Allow Running When Locked**.
7. Test: set an alarm two minutes ahead, lock the phone, stop the alarm.

*Traps.* An automation that arrives on another device through iCloud is switched off there. Leave it so, or two devices speak at once. Do not use the "notification received" trigger for anything: it loses events.

## When something does not work
Look at what the server said: put **Show Result** with **Contents of URL** after the call.

| It says | Do this |
|---|---|
| `the token is missing or wrong` | The header is `Bearer`, one space, the token, with nothing before or after it |
| `this name is not allowed` | Add the machine's name to `extra_hosts` and restart the service |
| `the body is not JSON in UTF-8` | Request Body is not set to JSON |
| `"url" is missing or not text` | The key is misspelled, or the value is empty |
| `there is nothing at this address` | The address after the machine's name is misspelled |
| `too many requests` | A shortcut runs in a loop |
| Nothing, or "could not connect" | Tailscale is off on the phone |

**A lost phone:** remove it in Tailscale's admin page, then on the server `python -m home_inbox new-token --replace`, restart the service, and type the new token into the other devices.
