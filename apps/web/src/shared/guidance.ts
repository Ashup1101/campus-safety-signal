// "What to do": short fixed steps in our own plain words, each topic with the official page it
// follows (IU's public emergency pages, read 2026-11-30). Nothing here is generated at runtime.
// Identical copy in the web and mobile apps (pytest drift test). No imports, so node --test can
// load it directly.

export interface GuidanceTopic {
  id: string;
  title: string;
  steps: string[];
  source: { label: string; url: string };
}

export const FIRST_STEP = "Call 911 if anyone is in danger.";
export const GUIDANCE_CHECKED = "2026-11-30";

const IU_EMERGENCY = "https://protect.iu.edu/emergency-continuity";
const IU_REPORT = {
  label: "IU: Report crime and safety concerns",
  url: "https://protect.iu.edu/report/campus-crime/index.html",
};

export const GUIDANCE: GuidanceTopic[] = [
  {
    id: "gunshots",
    title: "I hear gunshots or see an attacker",
    steps: [
      "Run if you can get out safely. Leave your things and help others out if you can.",
      "Hide if you can't get out: lock or block the door, turn off lights, silence your phone.",
      "Fight only as a last resort, when your life is in danger. Act together and commit.",
      "Call 911 when it is safe. Say where you are and what you saw.",
      "When police arrive, keep your hands empty and visible and do what they say.",
    ],
    source: {
      label: "IU: Active shooter or aggressor",
      url: `${IU_EMERGENCY}/emergency-situations/active-shooter.html`,
    },
  },
  {
    id: "tornado",
    title: "Tornado warning",
    steps: [
      "A warning means take shelter now. A watch means tornadoes are possible: be ready.",
      "Go to the lowest floor, into an inside room or hallway away from windows.",
      "Crouch down and cover your head and neck. Get under something sturdy if you can.",
      "Outside? Get into the nearest sturdy building. Cars and tents are not safe.",
      "Stay there until the warning ends.",
    ],
    source: {
      label: "IU: Tornadoes",
      url: `${IU_EMERGENCY}/emergency-situations/natural-hazards/tornadoes.html`,
    },
  },
  {
    id: "shelter",
    title: "Told to shelter in place",
    steps: [
      "Get inside the nearest building and stay there.",
      "Pick a small inside room with few or no windows.",
      "Close doors and windows. Follow what the official alert says.",
      "Stay until an official message says it is over.",
    ],
    source: { label: "IU: Sheltering procedures", url: `${IU_EMERGENCY}/sheltering.html` },
  },
  {
    id: "fight",
    title: "I see a fight or an assault",
    steps: [
      "Call 911. Say where it is, what you see, and whether anyone is hurt.",
      "Keep yourself safe. Don't step in if it could put you in danger.",
      "Remember what you can: how many people, clothing, which way they went.",
      "Once it is safe, stay with anyone who is hurt until help arrives.",
    ],
    source: IU_REPORT,
  },
  {
    id: "break-in",
    title: "A break-in or burglary",
    steps: [
      "If someone may still be inside, don't go in. Leave and call 911 from a safe place.",
      "Don't touch or move anything. Police may need it as it is.",
      "If it already happened and no one is in danger, call your campus police.",
      "List what is missing once police say it is OK.",
    ],
    source: IU_REPORT,
  },
  {
    id: "medical",
    title: "Someone needs medical help",
    steps: [
      "Call 911. Give the address, what happened, and whether the person is awake and breathing.",
      "Don't move someone who is badly hurt unless staying put puts them in danger.",
      "If they are not breathing, send someone for an AED and follow the dispatcher.",
      "Stay with them until help arrives.",
    ],
    source: {
      label: "IU: Medical and mental health emergencies",
      url: `${IU_EMERGENCY}/emergency-situations/medical-mental/index.html`,
    },
  },
];
