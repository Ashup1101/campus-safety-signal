// Draft privacy policy and terms for the local pilot. Plain data so a lawyer can review the words
// and the pages render them as written. Version strings match the consent records (consents.py).

export interface LegalDoc {
  title: string;
  version: string;
  updated: string;
  sections: { heading: string; paragraphs: string[] }[];
}

export const DRAFT_BANNER = "Draft: needs legal review. Not in effect; for the local pilot demo only.";

export const PRIVACY: LegalDoc = {
  title: "Privacy policy (draft)",
  version: "2026-11-draft-1",
  updated: "2026-12-03",
  sections: [
    {
      heading: "What this service is",
      paragraphs: [
        "Campus Safety Signal relays official IU alerts and shows patterns built from public data. It is not an official IU service.",
      ],
    },
    {
      heading: "What we hold about you",
      paragraphs: [
        "Your account: email address, display name and role (student or parent), and who you are linked with and the relationship you chose.",
        "Your choices: which features you agreed to (with the policy version and time), your watch zones, and your subscription settings.",
        "Survey answers as numbers only, and counts of how alerts reached your devices.",
        "Your notification choices: which kinds of alerts reach your phone as a push. Turning a kind off never hides an alert inside the app.",
        "Feedback you send from Settings: its text, your role and the time. Never your location or device details, and feedback cannot contain contact details.",
        "Comments you post under a live alert: the words as you typed them, which alert, and the time. Your location is checked once when you post and never saved, and other people see only \"student nearby\", never your name.",
      ],
    },
    {
      heading: "What we never hold",
      paragraphs: [
        "Your location history. Live location is shared only when you turn sharing on, held in memory while a linked parent is viewing, and never saved.",
        "Check-in answers: your phone sends one word (in your home area, near home or on campus, or away) to the parent who asked, and it is not kept. Your home area stays on your phone.",
        "Where you were for Busy now. If you turn Busy now on, your phone checks in every 3 minutes while the app is open. The server places the point on the nearest street block and any listed public place, then drops the point; only that place and the time stay in memory for 10 minutes, to count people. Nothing is written to a database or a log, and closing the app or turning Busy now off forgets you at once.",
        "Where you were for a Crowded here report. A report is one tap, sent only when you press the button. Your location is used once to find the place you're at, then dropped; only that place and the time stay in memory for 20 minutes. You can take it back while it counts, deleting your account forgets it, and nothing is written to a database or a log.",
      ],
    },
    {
      heading: "Consent",
      paragraphs: [
        "Precise location, sharing with parents, community notes, Busy now, digests and briefings each need your yes, asked when you first use them. Busy now is off until you say yes, and looking at the Busy now map never needs it. You can say no and still get official alerts.",
        "You can withdraw any consent in Settings; the feature stops at once.",
      ],
    },
    {
      heading: "How long we keep things",
      paragraphs: [
        "Community notes and comments, with any reports on them, are deleted 24 hours after the incident closes. Feedback is deleted after 90 days. Sign-in links expire after 15 minutes.",
        "Everything else stays until you delete your account.",
      ],
    },
    {
      heading: "Deleting your data",
      paragraphs: [
        "Delete my account (Settings) removes your account, links, invites, zones, inbox, consents, subscriptions, notes, notification choices, feedback and survey answers right away. Deleted records are overwritten in the database.",
      ],
    },
    {
      heading: "Contact",
      paragraphs: ["Questions about this draft: open an issue on the project's public repository."],
    },
  ],
};

export const TERMS: LegalDoc = {
  title: "Terms of use (draft)",
  version: "2026-11-draft-1",
  updated: "2026-12-03",
  sections: [
    {
      heading: "Not an emergency service",
      paragraphs: [
        "In an emergency call 911. This service can be late, incomplete or unavailable, and it relays IU's own words without changing them.",
      ],
    },
    {
      heading: "Not an official IU service",
      paragraphs: ["IU and IUPD do not run or endorse this demo. Official alerts come from IU's public channels."],
    },
    {
      heading: "Community notes",
      paragraphs: [
        "Notes are unverified. Do not post names, descriptions of people, contact details, links or requests for money. Do not stay in an unsafe place to post.",
        "Notes can be hidden by reports or moderators, and IU can switch them off.",
      ],
    },
    {
      heading: "Alerts on your screen",
      paragraphs: [
        "When an official alert is live the app shows it full screen with IU's words unchanged, the area it names, call buttons and steps for what to do. The steps are general guidance with their sources, not instructions from IU.",
        "You choose which kinds of alerts reach your phone as a push; the alert still shows in the app.",
      ],
    },
    {
      heading: "Feedback",
      paragraphs: ["Feedback is read by the pilot team without your name. Do not include names, phone numbers, emails or links."],
    },
    {
      heading: "Comments under an alert",
      paragraphs: [
        "Students near the area named in a live alert may post short comments. They are unverified and are not official information: always follow the official alert.",
        "Comments may not name or describe people, share contact details or links, or say an area is safe before the official all-clear. Some comments wait for review, readers can report a comment, and campus police can hide comments or close them. Do not stay in an unsafe place to post.",
      ],
    },
    {
      heading: "Busy now",
      paragraphs: [
        "Busy now shows street blocks and public places where 5 or more students who chose to share are right now, as Busy or Very busy. It never shows who, never a number, and never names a business.",
        "It is a rough picture from students who opted in, not a count of everyone there, and it says nothing about whether a place is safe. Do not use it to find or follow a person.",
        "Students can also tap Crowded here to say the place they're at is crowded. A place shows as \"Students say crowded\" only once 5 or more students report it within 20 minutes, and never who. Each student counts once, and reports are limited to one every 2 minutes and 6 an hour. Do not report a place you are not at. Campus police can switch Crowded here reports off, which forgets every report at once.",
      ],
    },
    {
      heading: "Weather on the map",
      paragraphs: [
        "The Weather layer draws the areas of National Weather Service warnings in force, taken from the warning itself. Always follow the official warning and local officials.",
      ],
    },
    {
      heading: "Activity levels and forecasts",
      paragraphs: [
        "Quiet, Elevated and High describe how often incidents or calls for service happened, not whether a place is safe. Calls for service are not crimes.",
      ],
    },
    {
      heading: "Changes",
      paragraphs: ["A new version will be shown with its date, and features that need consent will ask again."],
    },
  ],
};
