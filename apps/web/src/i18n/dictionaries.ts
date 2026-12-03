/**
 * Complete trilingual UI dictionaries (English, Hindi, Malayalam) with guaranteed key parity (Page 3, 8).
 */

export type SupportedLocale = "en" | "hi" | "ml";

export const SUPPORTED_LOCALES: readonly SupportedLocale[] = ["en", "hi", "ml"] as const;

export const LOCALE_LABELS: Record<SupportedLocale, string> = {
  en: "English",
  hi: "हिन्दी (Hindi)",
  ml: "മലയാളം (Malayalam)",
};

export interface UiDictionary {
  siteTitle: string;
  siteSubtitle: string;
  skipToContent: string;
  navHome: string;
  navAsk: string;
  navPrivate: string;
  navSchemes: string;
  navStatus: string;
  navStaff: string;
  speakToStaff: string;
  emergencyHeading: string;
  emergencyNoDispatch: string;
  emergencyUnconfigured: string;
  howItWorksTitle: string;
  howItWorksBody: string;
  directoryTitle: string;
  directoryEmpty: string;
  noticesTitle: string;
  noticesPauseLabel: string;
  noticesResumeLabel: string;
  searchPlaceholder: string;
  searchButton: string;
  askTitle: string;
  askSubtitle: string;
  jurisdictionLabel: string;
  serviceLabel: string;
  topicLabel: string;
  questionLabel: string;
  submitQuestion: string;
  nextActionHeading: string;
  conditionsHeading: string;
  exceptionsHeading: string;
  feesHeading: string;
  deadlinesHeading: string;
  sourcesHeading: string;
  feedbackHeading: string;
  feedbackSubmit: string;
  privateTransitionTitle: string;
  privateTransitionExplain: string;
  sharedDeviceModeLabel: string;
  sharedDeviceWarning: string;
  signOutClear: string;
  supersededWarning: string;
  officialRecordsNotice: string;
  unconnectedServiceNotice: string;
  voiceRecordStart: string;
  voiceRecordStop: string;
  voiceUnavailable: string;
  staffWorkspaceTitle: string;
  statusPageTitle: string;
}

export const DICTIONARIES: Record<SupportedLocale, UiDictionary> = {
  en: {
    siteTitle: "CivicOne",
    siteSubtitle: "Official guidance for housing, permits, and social services",
    skipToContent: "Skip to main content",
    navHome: "Service Directory",
    navAsk: "Ask a Question",
    navPrivate: "Personal Dashboard",
    navSchemes: "Scheme Eligibility",
    navStatus: "Service Status",
    navStaff: "Staff Entry",
    speakToStaff: "Speak to staff",
    emergencyHeading: "Emergency Guidance (Available Without JavaScript)",
    emergencyNoDispatch: "This service provides verified contact details only and does not dispatch emergency responders.",
    emergencyUnconfigured: "No signed municipal emergency bundle is currently registered. Contact your official local emergency helpline directly.",
    howItWorksTitle: "How this service works",
    howItWorksBody: "Public guidance is anonymous and cites approved official records. Personal case status, document uploads, and applications stay inside authenticated agency systems.",
    directoryTitle: "Municipal Service Directory",
    directoryEmpty: "No services are currently published in this directory. Agency knowledge owners register verified services before public launch.",
    noticesTitle: "Official Public Notices",
    noticesPauseLabel: "Pause alerts",
    noticesResumeLabel: "Resume alerts",
    searchPlaceholder: "Search registered municipal services",
    searchButton: "Search",
    askTitle: "CivicOne Chat Assistant",
    askSubtitle: "Ask follow-up questions naturally. Your conversation context is retained privately; only approved topic codes enter public policy search.",
    jurisdictionLabel: "Jurisdiction code",
    serviceLabel: "Service (optional)",
    topicLabel: "Approved topic (optional)",
    questionLabel: "Describe your public policy question",
    submitQuestion: "Check approved guidance",
    nextActionHeading: "Next action",
    conditionsHeading: "Conditions",
    exceptionsHeading: "Exceptions",
    feesHeading: "Fees / amounts",
    deadlinesHeading: "Dates / deadlines",
    sourcesHeading: "Verified official sources",
    feedbackHeading: "Report an error or request correction",
    feedbackSubmit: "Submit report",
    privateTransitionTitle: "Continue to Secure Agency Casework",
    privateTransitionExplain: "Sign-in is required to protect your personal details and connect to official departmental registers. Only your selected service and approved public context transfer via a one-use server reference.",
    sharedDeviceModeLabel: "Shared-device mode (do not save chats or browser cache)",
    sharedDeviceWarning: "Shared-device mode is active: conversation history will not be saved, and signing out clears browser cache.",
    signOutClear: "Sign out & clear device session",
    supersededWarning: "Policy updated: one or more answers in this saved conversation were based on an earlier policy version.",
    officialRecordsNotice: "Deleting saved chats removes conversation history here, while official submitted case records remain retained under statutory retention rules.",
    unconnectedServiceNotice: "This external agency integration is not yet connected. Use the official alternative channel or Speak to staff.",
    voiceRecordStart: "Start private voice input",
    voiceRecordStop: "Stop recording",
    voiceUnavailable: "Voice transcription is not connected; type your question or request an interpreter via Speak to staff.",
    staffWorkspaceTitle: "Municipal Staff Workspaces",
    statusPageTitle: "Independent Public Service Status",
  },
  hi: {
    siteTitle: "CivicOne",
    siteSubtitle: "आवास, परमिट और सामाजिक सेवाओं के लिए आधिकारिक मार्गदर्शन",
    skipToContent: "मुख्य सामग्री पर जाएं",
    navHome: "सेवा निर्देशिका",
    navAsk: "प्रश्न पूछें",
    navPrivate: "व्यक्तिगत डैशबोर्ड",
    navSchemes: "योजना पात्रता",
    navStatus: "सेवा स्थिति",
    navStaff: "कर्मचारी प्रवेश",
    speakToStaff: "कर्मचारी से बात करें",
    emergencyHeading: "आपातकालीन मार्गदर्शन (जावास्क्रिप्ट के बिना भी उपलब्ध)",
    emergencyNoDispatch: "यह सेवा केवल सत्यापित संपर्क विवरण प्रदान करती है और आपातकालीन दल नहीं भेजती है।",
    emergencyUnconfigured: "वर्तमान में कोई हस्ताक्षरित नगरपालिका आपातकालीन पैकेज पंजीकृत नहीं है। कृपया सीधे आधिकारिक आपातकालीन हेल्पलाइन पर संपर्क करें।",
    howItWorksTitle: "यह सेवा कैसे काम करती है",
    howItWorksBody: "सार्वजनिक मार्गदर्शन गुमनाम है और स्वीकृत आधिकारिक रिकॉर्ड का हवाला देता है। व्यक्तिगत मामले, दस्तावेज़ और आवेदन सुरक्षित एजेंसी सिस्टम के भीतर रहते हैं।",
    directoryTitle: "नगरपालिका सेवा निर्देशिका",
    directoryEmpty: "इस निर्देशिका में अभी कोई सेवा प्रकाशित नहीं है। एजेंसी के ज्ञान स्वामी सत्यापित सेवाओं को पंजीकृत करते हैं।",
    noticesTitle: "आधिकारिक सार्वजनिक सूचनाएं",
    noticesPauseLabel: "अलर्ट रोकें",
    noticesResumeLabel: "अलर्ट फिर शुरू करें",
    searchPlaceholder: "पंजीकृत नगरपालिका सेवाएं खोजें",
    searchButton: "खोजें",
    askTitle: "CivicOne चैट सहायक",
    askSubtitle: "स्वाभाविक रूप से अनुवर्ती प्रश्न पूछें। संदर्भ निजी रूप से सुरक्षित रहता है और केवल स्वीकृत विषय कोड नीति खोज में जाते हैं।",
    jurisdictionLabel: "क्षेत्राधिकार कोड",
    serviceLabel: "सेवा (वैकल्पिक)",
    topicLabel: "स्वीकृत विषय (वैकल्पिक)",
    questionLabel: "अपना सार्वजनिक नीति प्रश्न लिखें",
    submitQuestion: "स्वीकृत मार्गदर्शन जांचें",
    nextActionHeading: "अगला कदम",
    conditionsHeading: "शर्तें",
    exceptionsHeading: "अपवाद",
    feesHeading: "शुल्क / राशि",
    deadlinesHeading: "तिथियां / समय-सीमा",
    sourcesHeading: "सत्यापित आधिकारिक स्रोत",
    feedbackHeading: "त्रुटि की रिपोर्ट करें या सुधार का अनुरोध करें",
    feedbackSubmit: "रिपोर्ट भेजें",
    privateTransitionTitle: "सुरक्षित एजेंसी केसवर्क जारी रखें",
    privateTransitionExplain: "आपकी व्यक्तिगत जानकारी की सुरक्षा के लिए साइन-इन आवश्यक है। केवल चयनित सेवा और स्वीकृत सार्वजनिक संदर्भ एकल-उपयोग सर्वर संदर्भ के माध्यम से स्थानांतरित होते हैं।",
    sharedDeviceModeLabel: "साझा-डिवाइस मोड (चैट या ब्राउज़र कैश सहेजें नहीं)",
    sharedDeviceWarning: "साझा-डिवाइस मोड सक्रिय है: बातचीत सहेजी नहीं जाएगी और साइन-आउट करने पर कैश साफ हो जाएगा।",
    signOutClear: "साइन आउट करें और सत्र साफ करें",
    supersededWarning: "नीति अपडेट की गई: इस सहेजी गई बातचीत के कुछ उत्तर पुराने नीति संस्करण पर आधारित थे।",
    officialRecordsNotice: "चैट हटाने से बातचीत का इतिहास हट जाता है, लेकिन आधिकारिक रूप से जमा किए गए मामले वैधानिक नियमों के तहत सुरक्षित रहते हैं।",
    unconnectedServiceNotice: "यह बाहरी एजेंसी एकीकरण अभी जुड़ा नहीं है। कृपया आधिकारिक वैकल्पिक माध्यम का उपयोग करें या कर्मचारी से बात करें।",
    voiceRecordStart: "निजी वॉइस इनपुट शुरू करें",
    voiceRecordStop: "रिकॉर्डिंग रोकें",
    voiceUnavailable: "वॉइस ट्रांसक्रिप्शन जुड़ा नहीं है; कृपया टाइप करें या कर्मचारी से दुभाषिया मांगें।",
    staffWorkspaceTitle: "नगरपालिका कर्मचारी कार्यक्षेत्र",
    statusPageTitle: "स्वतंत्र सार्वजनिक सेवा स्थिति",
  },
  ml: {
    siteTitle: "CivicOne",
    siteSubtitle: "ഭവന, പെർമിറ്റ്, സാമൂഹിക സേവനങ്ങൾക്കുള്ള ഔദ്യോഗിക മാർഗ്ഗനിർദ്ദേശം",
    skipToContent: "പ്രധാന ഉള്ളടക്കത്തിലേക്ക് പോകുക",
    navHome: "സേവന ഡയറക്ടറി",
    navAsk: "ചോദ്യം ചോദിക്കുക",
    navPrivate: "വ്യക്തിഗത ഡാഷ്‌ബോർഡ്",
    navSchemes: "പദ്ധതി യോഗ്യത",
    navStatus: "സേവന നില",
    navStaff: "ജീവനക്കാർക്കുള്ള പ്രവേശനം",
    speakToStaff: "ജീവനക്കാരുമായി സംസാരിക്കുക",
    emergencyHeading: "അടിയന്തിര മാർഗ്ഗനിർദ്ദേശം (ജാവാസ്ക്രിപ്റ്റ് ഇല്ലാതെയും ലഭ്യമാണ്)",
    emergencyNoDispatch: "ഈ സേവനം പരിശോധിച്ച ഔദ്യോഗിക ബന്ധപ്പെടൽ വിവരങ്ങൾ മാത്രം നൽകുന്നു; അടിയന്തിര സംഘങ്ങളെ അയയ്ക്കുന്നില്ല.",
    emergencyUnconfigured: "ഒപ്പിട്ട മുനിസിപ്പൽ അടിയന്തിര പാക്കേജ് നിലവിൽ രജിസ്റ്റർ ചെയ്തിട്ടില്ല. ഔദ്യോഗിക പ്രാദേശിക അടിയന്തിര ഹെൽപ്പ്‌ലൈനിൽ നേരിട്ട് ബന്ധപ്പെടുക.",
    howItWorksTitle: "ഈ സേവനം എങ്ങനെ പ്രവർത്തിക്കുന്നു",
    howItWorksBody: "പൊതു മാർഗ്ഗനിർദ്ദേശം അജ്ഞാതവും അംഗീകൃത ഔദ്യോഗിക രേഖകളെ അടിസ്ഥാനമാക്കിയുള്ളതുമാണ്. വ്യക്തിഗത അപേക്ഷകളും രേഖകളും സുരക്ഷിത ഏജൻസി സംവിധാനങ്ങളിൽ സൂക്ഷിക്കുന്നു.",
    directoryTitle: "മുനിസിപ്പൽ സേവന ഡയറക്ടറി",
    directoryEmpty: "ഈ ഡയറക്ടറിയിൽ നിലവിൽ സേവനങ്ങൾ പ്രസിദ്ധീകരിച്ചിട്ടില്ല. ഏജൻസി നോളജ് ഉടമകൾ പരിശോധിച്ച സേവനങ്ങൾ രജിസ്റ്റർ ചെയ്യുന്നു.",
    noticesTitle: "ഔദ്യോഗിക പൊതു അറിയിപ്പുകൾ",
    noticesPauseLabel: "അറിയിപ്പുകൾ താൽക്കാലികമായി നിർത്തുക",
    noticesResumeLabel: "അറിയിപ്പുകൾ പുനരാരംഭിക്കുക",
    searchPlaceholder: "രജിസ്റ്റർ ചെയ്ത മുനിസിപ്പൽ സേവനങ്ങൾ തിരയുക",
    searchButton: "തിരയുക",
    askTitle: "CivicOne ചാറ്റ് സഹായി",
    askSubtitle: "തുടർചോദ്യങ്ങൾ ചോദിക്കുക. നിങ്ങളുടെ സംഭാഷണ പശ്ചാത്തലം സ്വകാര്യമായി നിലനിർത്തുന്നു; അംഗീകൃത വിഷയ കോഡുകൾ മാത്രമേ നയ തിരയലിൽ എത്തൂ.",
    jurisdictionLabel: "അധികാരപരിധി കോഡ്",
    serviceLabel: "സേവനം (ഐച്ഛികം)",
    topicLabel: "അംഗീകൃത വിഷയം (ഐച്ഛികം)",
    questionLabel: "നിങ്ങളുടെ പൊതുനയ ചോദ്യം എഴുതുക",
    submitQuestion: "അംഗീകൃത മാർഗ്ഗനിർദ്ദേശം പരിശോധിക്കുക",
    nextActionHeading: "അടുത്ത നടപടി",
    conditionsHeading: "വ്യവസ്ഥകൾ",
    exceptionsHeading: "ഒഴിവാക്കലുകൾ",
    feesHeading: "ഫീസ് / തുക",
    deadlinesHeading: "തീയതികൾ / സമയപരിധി",
    sourcesHeading: "പരിശോധിച്ച ഔദ്യോഗിക ഉറവിടങ്ങൾ",
    feedbackHeading: "പിശക് റിപ്പോർട്ട് ചെയ്യുക അല്ലെങ്കിൽ തിരുത്തൽ ആവശ്യപ്പെടുക",
    feedbackSubmit: "റിപ്പോർട്ട് സമർപ്പിക്കുക",
    privateTransitionTitle: "സുരക്ഷിത ഏജൻസി കേസ്‌വർക്കിലേക്ക് തുടരുക",
    privateTransitionExplain: "നിങ്ങളുടെ വ്യക്തിഗത വിവരങ്ങൾ സംരക്ഷിക്കാൻ സൈൻ-ഇൻ ആവശ്യമാണ്. തിരഞ്ഞെടുത്ത സേവനവും അംഗീകൃത പൊതു പശ്ചാത്തലവും മാത്രമാണ് ഒറ്റത്തവണ സെർവർ റഫറൻസ് വഴി കൈമാറുന്നത്.",
    sharedDeviceModeLabel: "പങ്കിട്ട ഉപകരണ മോഡ് (ചാറ്റുകളും കാഷും സംരക്ഷിക്കരുത്)",
    sharedDeviceWarning: "പങ്കിട്ട ഉപകരണ മോഡ് സജീവമാണ്: സംഭാഷണ ചരിത്രം സംരക്ഷിക്കില്ല, സൈൻ-ഔട്ട് ചെയ്യുമ്പോൾ കാഷ് മായ്ക്കും.",
    signOutClear: "സൈൻ ഔട്ട് ചെയ്ത് സെഷൻ മായ്ക്കുക",
    supersededWarning: "നയം പുതുക്കി: ഈ സംരക്ഷിച്ച സംഭാഷണത്തിലെ ചില ഉത്തരങ്ങൾ പഴയ നയ പതിപ്പിനെ അടിസ്ഥാനമാക്കിയുള്ളതാണ്.",
    officialRecordsNotice: "ചാറ്റ് ഇല്ലാതാക്കുന്നത് ഇവിടെയുള്ള ചരിത്രം നീക്കംചെയ്യുന്നു; സമർപ്പിച്ച ഔദ്യോഗിക കേസ് രേഖകൾ നിയമപരമായ കാലയളവിൽ സൂക്ഷിക്കപ്പെടും.",
    unconnectedServiceNotice: "ഈ ബാഹ്യ ഏജൻസി സംയോജനം ഇതുവരെ ബന്ധിപ്പിച്ചിട്ടില്ല. ഔദ്യോഗിക ബദൽ മാർഗ്ഗം ഉപയോഗിക്കുകയോ ജീവനക്കാരുമായി സംസാരിക്കുകയോ ചെയ്യുക.",
    voiceRecordStart: "സ്വകാര്യ ശബ്ദ ഇൻപുട്ട് ആരംഭിക്കുക",
    voiceRecordStop: "റെക്കോർഡിംഗ് നിർത്തുക",
    voiceUnavailable: "വോയ്സ് ട്രാൻസ്ക്രിപ്ഷൻ ബന്ധിപ്പിച്ചിട്ടില്ല; ദയവായി ടൈപ്പ് ചെയ്യുകയോ ദ്വിഭാഷിയെ ആവശ്യപ്പെടുകയോ ചെയ്യുക.",
    staffWorkspaceTitle: "മുനിസിപ്പൽ ജീവനക്കാരുടെ വർക്ക്‌സ്പേസുകൾ",
    statusPageTitle: "സ്വതന്ത്ര പൊതുസേവന നില",
  },
};

export function normalizeLocale(input: string): SupportedLocale {
  if (input === "hi" || input === "ml") return input;
  return "en";
}
