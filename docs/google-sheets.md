# Leads to Google Sheets (no Zapier)

Kotha can already POST every call's leads to `WEBHOOK_URL` (see
`integrations.py`). Point that URL at a small Google Apps Script web app and
each lead becomes a row in a Google Sheet — no Zapier, no extra server, no
new dependencies.

The payload Kotha sends once per call is:

```json
{
  "event": "call.ended",
  "business": "Your Business",
  "caller": "+8801...",
  "leads": [{ "...": "one object per captured lead" }]
}
```

## 1. Create the sheet

1. Create a Google Sheet and rename the first tab to `Leads`.
2. Put a header row in row 1. The script below fills each column from the
   header name, so use any lead field names you capture, for example:

   `received_at | event | business | caller | name | phone | need | lead_json`

   `received_at`, `event`, `business`, `caller` and `lead_json` (the whole
   lead object as JSON, so nothing is lost) are always available; any other
   header is read from the lead object itself.

## 2. Add the Apps Script

In the sheet: **Extensions → Apps Script**, replace the default code with:

```javascript
function doPost(e) {
  var expected = PropertiesService.getScriptProperties().getProperty('WEBHOOK_SECRET');
  if (expected && e.parameter.secret !== expected) {
    return ContentService.createTextOutput('forbidden');
  }
  var payload = JSON.parse(e.postData.contents);
  var sheet = SpreadsheetApp.getActiveSpreadsheet().getSheetByName('Leads');
  var headers = sheet.getRange(1, 1, 1, sheet.getLastColumn()).getValues()[0];
  (payload.leads || []).forEach(function (lead) {
    var values = {
      received_at: new Date(),
      event: payload.event || '',
      business: payload.business || '',
      caller: payload.caller || '',
      lead_json: JSON.stringify(lead)
    };
    sheet.appendRow(headers.map(function (header) {
      if (header in values) return values[header];
      return lead[header] != null ? lead[header] : '';
    }));
  });
  return ContentService.createTextOutput('ok');
}
```

Then set the shared secret: **Project Settings → Script Properties → Add
script property**, name `WEBHOOK_SECRET`, value a long random string.

> Apps Script web apps cannot read custom request headers, so the secret
> travels as a `?secret=` query parameter. Treat the full URL as a password:
> don't commit it, and rotate the secret if it leaks.

## 3. Deploy it as a web app

1. **Deploy → New deployment → Web app**.
2. **Execute as:** Me. **Who has access:** Anyone (the secret above is what
   keeps strangers from writing rows).
3. Authorize, then copy the web app URL (it ends in `/exec`).

## 4. Point Kotha at it

```bash
WEBHOOK_URL=https://script.google.com/macros/s/AKfyc.../exec?secret=YOUR_SECRET
```

Restart Kotha. After the next call, each captured lead is appended as a row
in the `Leads` tab. Telegram notifications keep working alongside this.

## Test it without a call

```bash
curl -X POST 'https://script.google.com/macros/s/AKfyc.../exec?secret=YOUR_SECRET' \
  -H 'Content-Type: application/json' \
  -d '{"event":"call.ended","business":"Test","caller":"+8801000000000","leads":[{"name":"Test Lead","phone":"+8801000000000","need":"price list"}]}'
```

A new row should appear in the sheet.

## Troubleshooting

- **A 302 redirect is normal.** Apps Script answers POSTs with a redirect to
  `script.googleusercontent.com`; `doPost` has already run by then, so don't
  retry the request or you'll append duplicate rows.
- **`forbidden` / no row:** the `secret` in `WEBHOOK_URL` doesn't match the
  `WEBHOOK_SECRET` script property.
- **Changes to the script don't take effect:** deploy a **new version**
  (Deploy → Manage deployments → edit → New version); the `/exec` URL stays
  the same.
- **Empty columns:** header names must match lead field names exactly
  (case-sensitive); `lead_json` always contains the full lead.
