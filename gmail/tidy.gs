/**
 * Gmail tidy: labels matching the Outlook folder scheme, a one-off backlog file-away,
 * and real Gmail filters so new mail sorts itself.
 *
 * Run from script.google.com in your own Google account (see gmail/README.md).
 *   preview()  read-only: how many inbox threads each rule would file
 *   run()      creates labels, files the inbox backlog, creates filters
 * Never deletes anything: "archive" only removes the Inbox label.
 */

// Same top-level names as the Outlook folders, so both accounts look alike.
const LABELS = [
  'Accounts & Security', 'Career', 'House', 'Life Admin', 'Media Server',
  'Money & Bills', 'Orders & Deliveries', 'Running & Events', 'Sentimental',
  'Travel', 'Wedding',
];

// label: null means archive with no label (noise). Real people aren't listed, so they stay.
const RULES = [
  { label: 'Accounts & Security',
    query: 'from:(accounts.google.com OR noreply-accounts@google.com OR eufymega.com OR torrminatorr.com OR zamunda.net)' },
  { label: 'Orders & Deliveries',
    query: 'from:(jdwetherspoon.co.uk OR googleplay-noreply@google.com OR payments-noreply@google.com)' },
  { label: 'Media Server', query: 'from:z2u.com' },
  { label: 'Travel',
    query: 'from:(yourparkingspace.co.uk OR southwesternrailway.com OR LNERonboardservice@noreplies.net)' },
  { label: 'Career', query: 'from:glassdoor.com' },
  { label: null,
    query: 'from:(premierleague.com OR asos.com OR kfc.co.uk OR google-maps-noreply@google.com OR ' +
      'googlewallet-noreply@google.com OR googletv-noreply@google.com OR google-gemini-noreply@google.com OR ' +
      'googleaistudio-noreply@google.com OR google-noreply@google.com OR no-reply@google.com OR ' +
      'noreply-maps-timeline@google.com OR noreply-local-guides@google.com OR googleassistant-noreply@google.com OR ' +
      'googlehome@google.com OR workspace-noreply@google.com OR CloudPlatform-noreply@google.com OR ' +
      'calendar-noreply@google.com)' },
];

function preview() {
  let total = 0;
  RULES.forEach(rule => {
    const n = inboxThreads_(rule.query).length;
    total += n;
    Logger.log(`${String(n).padStart(4)}  ${rule.label || '(archive, no label)'}`);
  });
  const left = GmailApp.search('in:inbox', 0, 500).length - total;
  Logger.log(`${String(total).padStart(4)}  to file; about ${left} stay in the inbox. Nothing changed.`);
}

function run() {
  const labels = {};
  LABELS.forEach(name => {
    labels[name] = GmailApp.getUserLabelByName(name) || GmailApp.createLabel(name);
  });

  RULES.forEach(rule => {
    const threads = inboxThreads_(rule.query);
    for (let i = 0; i < threads.length; i += 100) {
      const chunk = threads.slice(i, i + 100);
      if (rule.label) labels[rule.label].addToThreads(chunk);
      GmailApp.moveThreadsToArchive(chunk);
    }
    Logger.log(`Filed ${threads.length}: ${rule.label || '(archive)'}`);
  });

  // Filters need the Gmail advanced service (Services > Gmail API in the editor).
  const ids = {};
  Gmail.Users.Labels.list('me').labels.forEach(l => { ids[l.name] = l.id; });
  const existing = (Gmail.Users.Settings.Filters.list('me').filter || [])
    .map(f => f.criteria && f.criteria.query);
  RULES.forEach(rule => {
    if (existing.includes(rule.query)) {
      Logger.log(`Filter exists: ${rule.label || '(archive)'}`);
      return;
    }
    const action = { removeLabelIds: ['INBOX'] };
    if (rule.label) action.addLabelIds = [ids[rule.label]];
    Gmail.Users.Settings.Filters.create({ criteria: { query: rule.query }, action }, 'me');
    Logger.log(`Filter created: ${rule.label || '(archive)'}`);
  });
  Logger.log('Done. Nothing was deleted.');
}

function inboxThreads_(query) {
  const out = [];
  for (let start = 0; ; start += 100) {
    const page = GmailApp.search(`in:inbox ${query}`, start, 100);
    out.push(...page);
    if (page.length < 100) return out;
  }
}
