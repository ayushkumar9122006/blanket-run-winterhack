// ALL screen text for sign-in, volunteer and shelter screens lives in this one file, in English and Hindi.
// To correct a Hindi word, change it in HI below. Nothing else needs to change.
// Each line has the same key in EN and HI. {name} marks a place where a number or a name is put in.
// The admin and keeper screens stay in English on purpose (see EnglishOnly at the bottom).
import { useSyncExternalStore } from "react";

export type Lang = "en" | "hi";

const EN = {
  // ----- header, footer, sign in -----
  "app.name": "Blanket Run",
  "app.footer": "Prototype with simulated shelters and volunteers.",
  "app.loading": "Loading…",
  "app.wait": "Please wait…",
  "app.notConnected": "This site is not connected to the server yet. Set the VITE_ variables from docs/DEPLOY.md and build again.",
  "lang.switchTo": "हिन्दी",
  "lang.switchLabel": "Show this page in Hindi",
  "auth.signin": "Sign in",
  "auth.signup": "Create your account",
  "auth.confirm": "Confirm your email",
  "auth.email": "Email",
  "auth.password": "Password",
  "auth.passwordHint": "At least 10 characters, with upper case, lower case and a number.",
  "auth.showPassword": "Show password",
  "auth.hidePassword": "Hide password",
  "auth.code": "Code from your email",
  "auth.newCode": "Send a new code",
  "auth.createButton": "Create account",
  "auth.confirmButton": "Confirm and sign in",
  "auth.newHere": "New here? Create an account",
  "auth.haveAccount": "I already have an account",
  "auth.codeSent": "We sent a code to your email. Enter it below.",
  "auth.newCodeSent": "We sent a new code.",
  "auth.signout": "Sign out",
  "auth.weAreOrg": "We are a shelter or collection point",
  // ----- sign-in errors from Cognito, by name -----
  "cognito.UsernameExistsException": "This email already has an account. Use Sign in instead.",
  "cognito.InvalidPasswordException": "Use at least 10 characters, with a lower case letter, an upper case letter and a number.",
  "cognito.CodeMismatchException": "That code is not right. Check your email and try again.",
  "cognito.ExpiredCodeException": "That code has expired. Choose 'Send a new code'.",
  "cognito.NotAuthorizedException": "The email or password is not right. Try again.",
  "cognito.UserNotConfirmedException": "Confirm your email first. Enter the code we sent you.",
  "cognito.InvalidParameterException": "Check the email address and password, then try again.",
  "cognito.LimitExceededException": "Too many tries. Wait a few minutes, then try again.",
  "cognito.TooManyRequestsException": "Too many tries. Wait a few minutes, then try again.",
  "cognito.other": "Something went wrong. Check your connection and try again.",
  // ----- errors from the server, by code (English screens show the server's own sentence) -----
  "error.NETWORK": "We could not reach the server. Check your connection and try again.",
  "error.INVALID": "Something you typed is not allowed. Check the numbers and words, then try again.",
  "error.NO_IDEMPOTENCY_KEY": "Something went wrong. Reload the page and try again.",
  "error.NO_TOKEN": "Please sign in again.",
  "error.FORBIDDEN": "You are not allowed to do this.",
  "error.SUSPENDED": "Your account is stopped. Contact the admin.",
  "error.NOT_FOUND": "We could not find this. Refresh the page.",
  "error.DUPLICATE_ORG": "This place or this person has already applied. Wait for the admin.",
  "error.WRONG_STATUS": "This changed while you were looking. Check the page for the latest and try again.",
  "error.TOO_MANY_STOPS": "This load already has 3 stops.",
  "error.ITEMS_IN_TRANSIT": "You still have a load. Deliver it, return it or release it first.",
  // ----- deleting your own account (volunteers only; others ask the admin) -----
  "acct.delete": "Delete my account",
  "acct.deleteQuestion": "This deletes your account and signs you out. Past deliveries stay in the history, without your name or email. This cannot be undone.",
  "acct.deleteYes": "Yes, delete my account",
  "acct.keep": "Keep my account",
  "acct.askAdmin": "To delete your account, ask the admin.",
  "error.NOT_ENOUGH_STOCK": "There are not enough items on the shelf.",
  "error.NOTHING_MATCHES": "No shelter needs this right now. Try again later.",
  "error.NEED_BELOW_DELIVERED": "The number cannot be lower than what was already delivered. Use Cancel request instead.",
  "error.HAS_ACTIVE_LOAD": "Finish or give back your load first.",
  "error.CONFLICT": "Many people are using this right now. Wait a moment and try again.",
  "error.APPLICANT_GONE": "This person has left. Refresh the page.",
  "error.ALREADY_CLAIMED": "Another volunteer took this load. Pick another one.",
  "error.ACTIVE_LOAD_EXISTS": "You already have a load. Finish it or give it back first.",
  "error.SERVER_ERROR": "Something went wrong on our side. Try again in a moment.",
  "error.ERROR": "Something went wrong. Try again.",
  // ----- words used on several screens -----
  "item.blanket": "blankets",
  "item.jacket": "jackets",
  "item.blanket.one": "Blankets",
  "item.jacket.one": "Jackets",
  "size.any": "any size",
  "size.Any": "Any size",
  "size.single": "single",
  "size.double": "double",
  "size.child": "child",
  "urgency.tonight": "Needed tonight",
  "urgency.this_week": "Needed this week",
  "urgency.later": "Needed later",
  "ledger.delivered": "Delivered",
  "ledger.onTheWay": "On the way",
  "ledger.promised": "Promised",
  "ledger.notAssigned": "Not assigned",
  "ledger.returned": "Returned",
  "time.min": "min",
  "time.s": "s",
  // ----- volunteer -----
  "vol.stop.CONFIRMED": "Promised",
  "vol.stop.PROPOSED": "Offered, waiting for your answer",
  "vol.stop.DELIVERED": "Delivered",
  "vol.stop.CANCELLED": "Cancelled",
  "vol.deliverQuestion": "How many did you hand over at {shelter}?",
  "vol.deliverHint": "Up to {qty}. If you hand over fewer, we look for another shelter for the rest.",
  "vol.delivered": "I delivered these",
  "vol.newStop": "New stop: {shelter}, {area}",
  "vol.answerWithin": "Answer within {time}. After that the offer goes away.",
  "vol.accept": "Accept this stop",
  "vol.cant": "I can't do this",
  "vol.cantQuestion": "We will look for another shelter for these {qty} {unit}. You will not be offered {shelter} again on this run.",
  "vol.cantYes": "Yes, I can't do this",
  "vol.keepOffer": "Keep the offer",
  "vol.holding": "You are holding {qty} {unit} safely. If a shelter asks for them, we will offer them to you.",
  "vol.adminAsked": "The admin has been asked to help. Keep the items safe until they answer.",
  "vol.hold": "Hold them safely",
  "vol.takeBack": "Take them back to {point}",
  "vol.takeBackQuestion": "The keeper confirms when you arrive. You cannot undo this, and the {qty} {unit} will not be offered to any shelter meanwhile.",
  "vol.takeBackYes": "Yes, take them back",
  "vol.keepHolding": "Keep holding",
  "vol.askAdmin": "Ask the admin for help",
  "vol.routeTitle.return": "Take these items back",
  "vol.routeTitle.changed": "Your route changed",
  "vol.routeTitle.nothing": "Some items have no shelter yet",
  "vol.noShelterYet": "{qty} {unit} have no shelter yet.",
  "vol.takeBackText": "Take the {qty} {unit} back to {point}. The keeper confirms when you arrive.",
  "vol.change.cancelled": "{shelter} cancelled its request.",
  "vol.change.reduced": "{shelter} now needs {now}, not {was}.",
  "vol.myRun": "My run",
  "vol.pickUpAt": "Pick it up at {point}.",
  "vol.haveWithYou": "You have these with you.",
  "vol.stopsInOrder": "Stops, in order",
  "vol.handed": "{done} of {qty}",
  "vol.cantDeliver": "I can't deliver here",
  "vol.cantDeliverQuestion": "These {qty} {unit} will not go to {shelter}. We will look for another shelter. You will not be offered {shelter} again on this run.",
  "vol.cantDeliverYes": "Yes, I can't deliver here",
  "vol.keepStop": "Keep this stop",
  "vol.noStops": "No stops are left on this run yet.",
  "vol.pickedUp": "I picked it up",
  "vol.release": "Release this load",
  "vol.releaseText": "The load goes back on the shelf for another volunteer. You can only do this before you pick it up.",
  "vol.releaseYes": "Yes, release it",
  "vol.keepLoad": "Keep this load",
  "vol.pickUp": "Pick up at {point}",
  "vol.deliverTo": "Deliver to {shelter}, {km} km away",
  "vol.claim": "Claim these {qty}",
  "vol.pending": "Your application for {org} is waiting for an admin. You can carry loads as a volunteer in the meantime.",
  "vol.rejected": "Your application for {org} was not approved. Contact the admin if this is a mistake.",
  "vol.loadsNear": "Loads near a need",
  "vol.justTaken": "This load was just taken. We refreshed the list. Pick another one.",
  "vol.noLoads": "No loads are waiting for a shelter right now. This page updates by itself.",
  "vol.earlier": "Earlier runs",
  "vol.pastDelivered": "{qty} {name} delivered",
  // ----- redesign: welcome, cards, route, run complete -----
  "welcome.title": "Warm blankets, to the right shelter, tonight.",
  "welcome.text": "Blanket Run helps volunteers carry donated blankets from collection points to night shelters in Patna, and keeps every count right when plans change.",
  "welcome.example": "Example: one load of 20 blankets, split between two shelters.",
  "ledger.label": "Load ledger",
  "ledger.offered": "Offered",
  "ledger.needed": "Still needed",
  // ----- the snowy town (one window is one blanket) -----
  "town.scale": "1 window is about {n} {unit}",
  "sky.yours": "are yours",
  "sky.onRoad": "on the road",
  "sky.delivered": "delivered",
  "sky.stillNeeded": "still needed",
  "welcome.sky": "Every blanket lights a window.",
  "welcome.houseA": "Shelter",
  "welcome.houseB": "Night shelter",
  "welcome.exampleKey": "Example: {n} delivered",
  "vol.deliverHere": "I delivered {qty} here",
  "vol.otherNumber": "Different number",
  "card.from": "From",
  "card.to": "To",
  "card.km": "{km} km",
  "vol.next": "Next stop",
  "done.title": "Run complete",
  "done.to": "{qty} to {shelter}",
  "done.delivered": "delivered",
  "done.returned": "{qty} returned",
  "done.thanks": "Thank you. Every blanket on this run is counted.",
  "done.dismiss": "Close",
  // ----- shelter -----
  "shel.status.OPEN": "Waiting for a volunteer",
  "shel.status.PARTLY_COVERED": "Partly covered",
  "shel.status.COVERED": "Covered, on the way",
  "shel.status.MET": "All delivered",
  "shel.status.CANCELLED": "Cancelled",
  "shel.whatNeed": "What do you need?",
  "shel.size": "Size",
  "shel.howSoon": "How soon?",
  "shel.howMany": "How many?",
  "shel.howManyHint": "A whole number from 1 to 500.",
  "shel.ask": "Ask for these items",
  "shel.stillNeeded": "Still needed",
  "shel.change": "Change the number",
  "shel.cancel": "Cancel request",
  "shel.cancelYes": "Yes, cancel it",
  "shel.newNumber": "New number needed",
  "shel.newNumberHint": "At least {min}. Use Cancel request for none.",
  "shel.save": "Save",
  "shel.keep": "Keep {n}",
  "shel.title": "{name}: our requests",
  "shel.new": "New request",
  "shel.back": "Back to my requests",
  "shel.none": "You have not asked for anything yet.",
  "shel.ourPlace": "Our place",
  // ----- apply -----
  "apply.title": "We are a shelter or collection point",
  "apply.intro": "Tell us who you are. An admin checks your answer, then your account can ask for or store blankets. Until then you can still carry loads as a volunteer.",
  "apply.weAre": "We are a",
  "apply.shelter": "Shelter (we need blankets)",
  "apply.point": "Collection point (we store blankets)",
  "apply.name": "Name of your place",
  "apply.nameHint": "2 to 80 letters or digits.",
  "apply.area": "Area",
  "apply.send": "Send application",
  "apply.back": "Back",
  // ----- Stage 7d: choose who you are before sign-in -----
  "start.title": "I am a…",
  "start.volunteer": "Volunteer",
  "start.volunteerHint": "I carry blankets to shelters",
  "start.shelter": "Shelter",
  "start.shelterHint": "We ask for blankets",
  "start.keeper": "Collection point",
  "start.keeperHint": "We store and hand out blankets",
  "start.admin": "Admin",
  "start.adminHint": "Team members only",
  "start.change": "Change",
  "start.signinVolunteer": "Sign in as a volunteer",
  "start.signinShelter": "Sign in as a shelter",
  "start.signinKeeper": "Sign in as a collection point",
  "start.signinAdmin": "Sign in as an admin",
  "start.adminNote": "Admin accounts are made by the team, not in the app.",
  "start.mismatch.volunteer": "This is a volunteer account, so we opened the volunteer screen.",
  "start.mismatch.shelter": "This is a shelter account, so we opened the shelter screen.",
  "start.mismatch.keeper": "This is a collection point account, so we opened the collection point screen.",
  "start.mismatch.admin": "This is an admin account, so we opened the admin screen.",
  "start.ok": "OK",
} as const;

export type TextKey = keyof typeof EN;

const HI: Record<TextKey, string> = {
  "app.name": "Blanket Run", // the project name stays the same in both languages
  "app.footer": "यह एक नमूना है। इसके शेल्टर और स्वयंसेवक असली नहीं, बनावटी हैं।",
  "app.loading": "खुल रहा है…",
  "app.wait": "कृपया रुकिए…",
  "app.notConnected": "यह साइट अभी सर्वर से जुड़ी नहीं है। docs/DEPLOY.md के VITE_ वाले मान भरकर दोबारा बनाइए।",
  "lang.switchTo": "English",
  "lang.switchLabel": "इस पेज को अंग्रेज़ी में देखें",
  "auth.signin": "साइन इन करें",
  "auth.signup": "अपना खाता बनाएँ",
  "auth.confirm": "अपना ईमेल पक्का करें",
  "auth.email": "ईमेल",
  "auth.password": "पासवर्ड",
  "auth.passwordHint": "कम से कम 10 अक्षर। बड़ा अक्षर, छोटा अक्षर और एक अंक ज़रूर हो।",
  "auth.showPassword": "पासवर्ड दिखाएँ",
  "auth.hidePassword": "पासवर्ड छिपाएँ",
  "auth.code": "ईमेल में आया कोड",
  "auth.newCode": "नया कोड भेजें",
  "auth.createButton": "खाता बनाएँ",
  "auth.confirmButton": "पक्का करें और साइन इन करें",
  "auth.newHere": "नए हैं? खाता बनाएँ",
  "auth.haveAccount": "मेरा खाता पहले से है",
  "auth.codeSent": "हमने आपके ईमेल पर कोड भेजा है। उसे नीचे लिखिए।",
  "auth.newCodeSent": "हमने नया कोड भेजा है।",
  "auth.signout": "साइन आउट करें",
  "auth.weAreOrg": "हम शेल्टर या कंबल जमा केंद्र हैं",
  "cognito.UsernameExistsException": "इस ईमेल का खाता पहले से है। साइन इन करें।",
  "cognito.InvalidPasswordException": "कम से कम 10 अक्षर रखिए। उनमें बड़ा अक्षर, छोटा अक्षर और एक अंक ज़रूर हो।",
  "cognito.CodeMismatchException": "यह कोड सही नहीं है। अपना ईमेल देखिए और दोबारा लिखिए।",
  "cognito.ExpiredCodeException": "इस कोड का समय खत्म हो गया। 'नया कोड भेजें' दबाइए।",
  "cognito.NotAuthorizedException": "ईमेल या पासवर्ड सही नहीं है। दोबारा कोशिश कीजिए।",
  "cognito.UserNotConfirmedException": "पहले अपना ईमेल पक्का कीजिए। हमारा भेजा कोड लिखिए।",
  "cognito.InvalidParameterException": "ईमेल और पासवर्ड देखिए, फिर दोबारा कोशिश कीजिए।",
  "cognito.LimitExceededException": "बहुत बार कोशिश हो गई। कुछ मिनट रुकिए, फिर करिए।",
  "cognito.TooManyRequestsException": "बहुत बार कोशिश हो गई। कुछ मिनट रुकिए, फिर करिए।",
  "cognito.other": "कुछ गड़बड़ हो गई। इंटरनेट देखिए और दोबारा कोशिश कीजिए।",
  "error.NETWORK": "सर्वर से जुड़ नहीं पाए। इंटरनेट देखिए और दोबारा कोशिश कीजिए।",
  "error.INVALID": "आपने जो लिखा वह ठीक नहीं है। संख्या और शब्द देखिए, फिर दोबारा कोशिश कीजिए।",
  "error.NO_IDEMPOTENCY_KEY": "कुछ गड़बड़ हो गई। पेज दोबारा खोलिए और फिर कोशिश कीजिए।",
  "error.NO_TOKEN": "कृपया दोबारा साइन इन कीजिए।",
  "error.FORBIDDEN": "आप यह काम नहीं कर सकते।",
  "error.SUSPENDED": "आपका खाता रोक दिया गया है। एडमिन से बात कीजिए।",
  "error.NOT_FOUND": "यह नहीं मिला। पेज ताज़ा कीजिए।",
  "error.DUPLICATE_ORG": "इस जगह या इस व्यक्ति ने पहले ही आवेदन दिया है। एडमिन का इंतज़ार कीजिए।",
  "error.WRONG_STATUS": "देखते-देखते यह बदल गया। पेज पर नई जानकारी देखिए, फिर कोशिश कीजिए।",
  "error.TOO_MANY_STOPS": "इस खेप में पहले से 3 पड़ाव हैं।",
  "error.ITEMS_IN_TRANSIT": "आपके पास अभी एक खेप है। पहले उसे पहुँचाइए, लौटाइए या छोड़िए।",
  "acct.delete": "मेरा खाता हटाएँ",
  "acct.deleteQuestion": "इससे आपका खाता हट जाएगा और आप साइन आउट हो जाएँगे। पिछली डिलीवरी इतिहास में रहेंगी, पर आपके नाम या ईमेल के बिना। यह वापस नहीं होगा।",
  "acct.deleteYes": "हाँ, मेरा खाता हटाइए",
  "acct.keep": "खाता रखिए",
  "acct.askAdmin": "खाता हटवाने के लिए एडमिन से कहिए।",
  "error.NOT_ENOUGH_STOCK": "अलमारी में इतना सामान नहीं है।",
  "error.NOTHING_MATCHES": "अभी किसी शेल्टर को इसकी ज़रूरत नहीं है। बाद में देखिए।",
  "error.NEED_BELOW_DELIVERED": "संख्या उससे कम नहीं हो सकती जितना पहुँच चुका है। इसकी जगह 'माँग रद्द करें' दबाइए।",
  "error.HAS_ACTIVE_LOAD": "पहले अपनी खेप पूरी कीजिए या लौटा दीजिए।",
  "error.CONFLICT": "अभी बहुत लोग यही कर रहे हैं। थोड़ा रुककर दोबारा कोशिश कीजिए।",
  "error.APPLICANT_GONE": "यह व्यक्ति जा चुका है। पेज ताज़ा कीजिए।",
  "error.ALREADY_CLAIMED": "यह खेप किसी और स्वयंसेवक ने ले ली। दूसरी चुनिए।",
  "error.ACTIVE_LOAD_EXISTS": "आपके पास पहले से एक खेप है। पहले उसे पूरा कीजिए या लौटा दीजिए।",
  "error.SERVER_ERROR": "हमारी तरफ़ से कुछ गड़बड़ हो गई। थोड़ी देर बाद कोशिश कीजिए।",
  "error.ERROR": "कुछ गड़बड़ हो गई। दोबारा कोशिश कीजिए।",
  "item.blanket": "कंबल",
  "item.jacket": "जैकेट",
  "item.blanket.one": "कंबल",
  "item.jacket.one": "जैकेट",
  "size.any": "कोई भी साइज़",
  "size.Any": "कोई भी साइज़",
  "size.single": "सिंगल",
  "size.double": "डबल",
  "size.child": "बच्चों का",
  "urgency.tonight": "आज रात चाहिए",
  "urgency.this_week": "इस हफ़्ते चाहिए",
  "urgency.later": "बाद में चाहिए",
  "ledger.delivered": "पहुँच गए",
  "ledger.onTheWay": "रास्ते में",
  "ledger.promised": "तय हुए",
  "ledger.notAssigned": "किसी को नहीं दिए",
  "ledger.returned": "लौटाए",
  "time.min": "मिनट",
  "time.s": "सेकंड",
  "vol.stop.CONFIRMED": "तय है",
  "vol.stop.PROPOSED": "प्रस्ताव आया है, आपके जवाब का इंतज़ार है",
  "vol.stop.DELIVERED": "पहुँचा दिए",
  "vol.stop.CANCELLED": "रद्द हुआ",
  "vol.deliverQuestion": "{shelter} में आपने कितने दिए?",
  "vol.deliverHint": "ज़्यादा से ज़्यादा {qty}। कम दिए तो बाकी के लिए हम दूसरा शेल्टर ढूँढेंगे।",
  "vol.delivered": "मैंने ये पहुँचा दिए",
  "vol.newStop": "नया पड़ाव: {shelter}, {area}",
  "vol.answerWithin": "{time} में जवाब दीजिए। उसके बाद यह प्रस्ताव खत्म हो जाएगा।",
  "vol.accept": "यह पड़ाव मंज़ूर है",
  "vol.cant": "मैं यह नहीं कर सकता",
  "vol.cantQuestion": "इन {qty} {unit} के लिए हम दूसरा शेल्टर ढूँढेंगे। इस फेरे में {shelter} का प्रस्ताव आपको दोबारा नहीं मिलेगा।",
  "vol.cantYes": "हाँ, मैं यह नहीं कर सकता",
  "vol.keepOffer": "प्रस्ताव रखिए",
  "vol.holding": "आप {qty} {unit} संभालकर रखे हुए हैं। कोई शेल्टर माँगेगा तो हम आपको बताएँगे।",
  "vol.adminAsked": "एडमिन से मदद माँगी गई है। जवाब आने तक सामान संभालकर रखिए।",
  "vol.hold": "संभालकर रखें",
  "vol.takeBack": "{point} वापस ले जाएँ",
  "vol.takeBackQuestion": "पहुँचने पर रखवाला पक्का करेगा। इसे वापस नहीं किया जा सकता, और तब तक ये {qty} {unit} किसी शेल्टर को नहीं दिए जाएँगे।",
  "vol.takeBackYes": "हाँ, वापस ले जाता हूँ",
  "vol.keepHolding": "अपने पास रखिए",
  "vol.askAdmin": "एडमिन से मदद माँगें",
  "vol.routeTitle.return": "ये सामान वापस ले जाइए",
  "vol.routeTitle.changed": "आपका रास्ता बदल गया",
  "vol.routeTitle.nothing": "कुछ सामान के लिए अभी कोई शेल्टर नहीं है",
  "vol.noShelterYet": "{qty} {unit} के लिए अभी कोई शेल्टर नहीं है।",
  "vol.takeBackText": "{qty} {unit} को {point} वापस ले जाइए। पहुँचने पर रखवाला पक्का करेगा।",
  "vol.change.cancelled": "{shelter} ने अपनी माँग रद्द कर दी।",
  "vol.change.reduced": "{shelter} को अब {now} चाहिए, {was} नहीं।",
  "vol.myRun": "मेरा फेरा",
  "vol.pickUpAt": "इसे {point} से उठाइए।",
  "vol.haveWithYou": "ये आपके पास हैं।",
  "vol.stopsInOrder": "पड़ाव, क्रम से",
  "vol.handed": "{qty} में से {done}",
  "vol.cantDeliver": "मैं यहाँ नहीं पहुँचा सकता",
  "vol.cantDeliverQuestion": "ये {qty} {unit} {shelter} नहीं जाएँगे। हम दूसरा शेल्टर ढूँढेंगे। इस फेरे में {shelter} का प्रस्ताव आपको दोबारा नहीं मिलेगा।",
  "vol.cantDeliverYes": "हाँ, मैं यहाँ नहीं पहुँचा सकता",
  "vol.keepStop": "यह पड़ाव रखिए",
  "vol.noStops": "इस फेरे में अभी कोई पड़ाव नहीं बचा है।",
  "vol.pickedUp": "मैंने उठा लिया",
  "vol.release": "यह खेप छोड़ दें",
  "vol.releaseText": "खेप वापस अलमारी में चली जाएगी, ताकि कोई और स्वयंसेवक ले सके। यह उठाने से पहले ही हो सकता है।",
  "vol.releaseYes": "हाँ, छोड़ दीजिए",
  "vol.keepLoad": "यह खेप रखिए",
  "vol.pickUp": "{point} से उठाइए",
  "vol.deliverTo": "{shelter} पहुँचाइए, {km} किमी दूर",
  "vol.claim": "ये {qty} ले लें",
  "vol.pending": "{org} के लिए आपका आवेदन एडमिन के पास है। तब तक आप स्वयंसेवक बनकर खेप पहुँचा सकते हैं।",
  "vol.rejected": "{org} के लिए आपका आवेदन मंज़ूर नहीं हुआ। गलती लगे तो एडमिन से बात कीजिए।",
  "vol.loadsNear": "ज़रूरत के पास की खेपें",
  "vol.justTaken": "यह खेप अभी किसी ने ले ली। हमने सूची नई कर दी है। दूसरी चुनिए।",
  "vol.noLoads": "अभी किसी शेल्टर के लिए कोई खेप तैयार नहीं है। यह पेज अपने आप नया होता रहता है।",
  "vol.earlier": "पिछले फेरे",
  "vol.pastDelivered": "{qty} {name} पहुँचाए",
  "welcome.title": "आज रात, सही शेल्टर तक, गर्म कंबल।",
  "welcome.text": "Blanket Run स्वयंसेवकों को दान के कंबल जमा केंद्रों से पटना के रैन बसेरों तक पहुँचाने में मदद करता है, और योजना बदलने पर भी हर गिनती सही रखता है।",
  "welcome.example": "उदाहरण: 20 कंबलों की एक खेप, दो शेल्टरों में बँटी हुई।",
  "ledger.label": "खेप का हिसाब",
  "ledger.offered": "प्रस्ताव आया",
  "ledger.needed": "अभी चाहिए",
  "town.scale": "1 खिड़की लगभग {n} {unit} के बराबर है",
  "sky.yours": "आपके ज़िम्मे",
  "sky.onRoad": "रास्ते में",
  "sky.delivered": "पहुँचाए",
  "sky.stillNeeded": "अभी चाहिए",
  "welcome.sky": "हर कंबल एक खिड़की रोशन करता है।",
  // Hindi drafted by Claude Code; a teammate must check these three lines.
  "welcome.houseA": "शेल्टर",
  "welcome.houseB": "रैन बसेरा",
  "welcome.exampleKey": "उदाहरण: {n} पहुँचाए",
  "vol.deliverHere": "मैंने यहाँ {qty} पहुँचा दिए",
  "vol.otherNumber": "दूसरी संख्या",
  "card.from": "कहाँ से",
  "card.to": "कहाँ तक",
  "card.km": "{km} किमी",
  "vol.next": "अगला पड़ाव",
  "done.title": "फेरा पूरा हुआ",
  "done.to": "{qty} {shelter} को",
  "done.delivered": "पहुँचाए",
  "done.returned": "{qty} लौटाए",
  "done.thanks": "धन्यवाद। इस फेरे का हर कंबल गिना गया है।",
  "done.dismiss": "बंद करें",
  "shel.status.OPEN": "स्वयंसेवक का इंतज़ार है",
  "shel.status.PARTLY_COVERED": "कुछ हिस्सा तय है",
  "shel.status.COVERED": "पूरा तय है, रास्ते में",
  "shel.status.MET": "सब पहुँच गया",
  "shel.status.CANCELLED": "रद्द हुई",
  "shel.whatNeed": "आपको क्या चाहिए?",
  "shel.size": "साइज़",
  "shel.howSoon": "कब तक चाहिए?",
  "shel.howMany": "कितने चाहिए?",
  "shel.howManyHint": "1 से 500 के बीच कोई पूरी संख्या।",
  "shel.ask": "ये सामान माँगें",
  "shel.stillNeeded": "अब भी चाहिए",
  "shel.change": "संख्या बदलें",
  "shel.cancel": "माँग रद्द करें",
  "shel.cancelYes": "हाँ, रद्द करें",
  "shel.newNumber": "नई संख्या",
  "shel.newNumberHint": "कम से कम {min}। कुछ नहीं चाहिए तो 'माँग रद्द करें' दबाइए।",
  "shel.save": "सेव करें",
  "shel.keep": "{n} ही रखें",
  "shel.title": "{name}: हमारी माँगें",
  "shel.new": "नई माँग",
  "shel.back": "मेरी माँगों पर लौटें",
  "shel.none": "आपने अभी कुछ नहीं माँगा है।",
  "shel.ourPlace": "हमारी जगह",
  "apply.title": "हम शेल्टर या कंबल जमा केंद्र हैं",
  "apply.intro": "बताइए आप कौन हैं। एडमिन आपका जवाब जाँचेगा, उसके बाद आपका खाता कंबल माँग या रख सकेगा। तब तक आप स्वयंसेवक बनकर खेप पहुँचा सकते हैं।",
  "apply.weAre": "हम हैं",
  "apply.shelter": "शेल्टर (हमें कंबल चाहिए)",
  "apply.point": "जमा केंद्र (हम कंबल रखते हैं)",
  "apply.name": "आपकी जगह का नाम",
  "apply.nameHint": "2 से 80 अक्षर या अंक।",
  "apply.area": "इलाका",
  "apply.send": "आवेदन भेजें",
  "apply.back": "वापस",
  // Stage 7d Hindi: drafted by Claude Code, a Hindi speaker on the team must check these lines before the video.
  "start.title": "मैं हूँ…",
  "start.volunteer": "स्वयंसेवक",
  "start.volunteerHint": "मैं शेल्टरों तक कंबल पहुँचाता/पहुँचाती हूँ",
  // Stage 7f Hindi: drafted by Claude Code, a Hindi speaker on the team must check the four-card lines before the video.
  "start.shelter": "शेल्टर",
  "start.shelterHint": "हम कंबल माँगते हैं",
  "start.keeper": "कंबल जमा केंद्र",
  "start.keeperHint": "हम कंबल रखते और बाँटते हैं",
  "start.admin": "एडमिन",
  "start.adminHint": "सिर्फ़ टीम के सदस्यों के लिए",
  "start.change": "बदलें",
  "start.signinVolunteer": "स्वयंसेवक के रूप में साइन इन करें",
  "start.signinShelter": "शेल्टर के रूप में साइन इन करें",
  "start.signinKeeper": "जमा केंद्र के रूप में साइन इन करें",
  "start.signinAdmin": "एडमिन के रूप में साइन इन करें",
  "start.adminNote": "एडमिन खाते टीम बनाती है, ऐप में नहीं बनते।",
  "start.mismatch.volunteer": "यह स्वयंसेवक का खाता है, इसलिए हमने स्वयंसेवक की स्क्रीन खोली है।",
  "start.mismatch.shelter": "यह शेल्टर का खाता है, इसलिए हमने शेल्टर की स्क्रीन खोली है।",
  "start.mismatch.keeper": "यह कंबल जमा केंद्र का खाता है, इसलिए हमने जमा केंद्र की स्क्रीन खोली है।",
  "start.mismatch.admin": "यह एडमिन का खाता है, इसलिए हमने एडमिन की स्क्रीन खोली है।",
  "start.ok": "ठीक है",
};

// ----- which language is on screen -----

const STORE = "blanket-run-lang";
const stored = (): Lang | null => {
  try { const v = localStorage.getItem(STORE); return v === "hi" || v === "en" ? v : null; } catch { return null; }
};

let chosen: Lang = stored() ?? "en";
let englishOnly = false; // admin and keeper screens: always English
const listeners = new Set<() => void>();
const tell = () => listeners.forEach((f) => f());

/** The language the person last picked in this browser, or null if they never did. */
export const savedChoice = stored;

export function setLang(lang: Lang) {
  chosen = lang;
  try { localStorage.setItem(STORE, lang); } catch { /* private mode: the choice lasts for this visit only */ }
  tell();
}

/** Used once after sign-in, when the profile (the server) already says which language this person uses. */
export function adoptLang(lang: Lang) {
  chosen = lang === "hi" ? "hi" : "en";
  try { localStorage.setItem(STORE, chosen); } catch { /* see above */ }
  tell();
}

export const currentLang = (): Lang => (englishOnly ? "en" : chosen);

/** Makes the component re-draw when the language changes. Call it once, high in the tree. */
export function useLang(): { lang: Lang; englishOnly: boolean } {
  const state = useSyncExternalStore((f) => { listeners.add(f); return () => { listeners.delete(f); }; },
    () => `${currentLang()}:${englishOnly}`);
  return { lang: state.slice(0, 2) as Lang, englishOnly: state.endsWith("true") };
}

/** Tell every screen that the language setting changed (after a quiet change). */
export const announce = tell;

/** `quiet` is for use while a component draws: it changes the flag but does not tell the other components. */
export function setEnglishOnly(on: boolean, quiet = false) {
  const changed = englishOnly !== on;
  englishOnly = on;
  if (changed && !quiet) tell();
}

export function t(key: TextKey, values: Record<string, string | number> = {}): string {
  const line = currentLang() === "hi" ? HI[key] : EN[key];
  return line.replace(/\{(\w+)\}/g, (_, name) => String(values[name] ?? ""));
}

/** The server's error code in the person's language. English screens keep the server's own sentence, which is more exact. */
export function errorText(code: string, serverMessage: string): string {
  const key = `error.${code}` as TextKey;
  if (currentLang() === "en") return serverMessage || (key in EN ? EN[key] : EN["error.ERROR"]);
  return key in HI ? HI[key] : HI["error.ERROR"];
}

export function cognitoText(name: string): string {
  const key = `cognito.${name}` as TextKey;
  return t(key in EN ? key : "cognito.other");
}

/** "blanket" -> "blankets" / "कंबल" */
export const itemName = (item: string) => t(`item.${item}` as TextKey);
export const itemTitle = (item: string) => t(`item.${item}.one` as TextKey);
/** "double" -> "डबल". Sizes without a Hindi word (S, M, L, XL) stay as they are. */
export const sizeName = (size: string) => (`size.${size}` in EN ? t(`size.${size}` as TextKey) : size);
export const urgencyName = (urgency: string) => t(`urgency.${urgency}` as TextKey);
export const stopStatus = (status: string) => t(`vol.stop.${status}` as TextKey);
export const requestStatus = (status: string) => t(`shel.status.${status}` as TextKey);

/** "14 min 32 s" / "14 मिनट 32 सेकंड" */
export function timeLeftWords(seconds: number): string {
  const minutes = Math.floor(seconds / 60);
  return minutes > 0 ? `${minutes} ${t("time.min")} ${String(seconds % 60).padStart(2, "0")} ${t("time.s")}` : `${seconds} ${t("time.s")}`;
}

/** For the tests only: both languages side by side. */
export const TEXT = { en: EN, hi: HI };
