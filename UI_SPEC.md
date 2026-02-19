# Engineering Design Spec: Email Triage PWA

## 1. Global Viewport & Reset Configuration

**Strict Requirement:** The app must behave indistinguishably from a native iOS application.

* **Meta Viewport:** `width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=no, viewport-fit=cover`.
* **Apple PWA Meta:**
* `apple-mobile-web-app-capable="yes"`
* `apple-mobile-web-app-status-bar-style="black-translucent"`


* **Base CSS:**
* Body Background: `#F2F2F7` (System Gray 6).
* Font Stack: System UI (`-apple-system`, `BlinkMacSystemFont`, `sans-serif`).
* Scrolling: `overscroll-behavior-y: none` (prevents "rubber-banding" of the whole page).
* Selection: `user-select: none` (prevents text highlighting on UI elements; allow only inside the Draft textarea).


* **Safe Areas:** All fixed headers/footers must respect `env(safe-area-inset-top)` and `env(safe-area-inset-bottom)`.

---

## 2. Component Hierarchy & Layout

### A. The "Feed" View (Z-Index: 10)

**Context:** The default view. A scrollable list of pending items.

#### 1. The Header (Sticky Top)

* **Height:** `60px` + Safe Area Top.
* **Background:** `bg-white/90` with `backdrop-blur-xl` and `border-b border-gray-200/50`.
* **Layout:** Flexbox, Space-Between.
* **Left Element:** Text `Inbox` (Font: `text-xl`, Weight: `font-bold`, Tracking: `tight`).
* **Right Element:**
* **Status Indicator:** A pill badge.
* **Logic:** `emails.length > 0` ? Show count (e.g., "5 PENDING" in Blue) : Show "SYNCED" (Green).
* **Refresh Icon:** `w-5 h-5` text-gray-400. Rotates 360deg when `loading=true`.



#### 2. The Card Component (The List Item)

**Context:** Represents a single email thread.

* **Container:** `bg-white`, `rounded-2xl` (approx 16-20px radius).
* **Shadow:** `shadow-[0_1px_3px_rgba(0,0,0,0.1)]`.
* **Spacing:** `mb-4`, `p-4`.
* **Interaction:** `active:scale-[0.98]`, `transition-transform`, `duration-100` (Tactile feedback).
* **Internal Layout (Grid/Flex):**
* **Row 1 (Metadata):**
* **Left:** Urgency Dot (`w-2.5 h-2.5 rounded-full`).
* High: `bg-red-500` + `animate-pulse`.
* Medium: `bg-yellow-500`.
* Low: `bg-blue-400`.


* **Center:** Subject Line. `font-bold`, `text-gray-900`, `truncate` (ellipsis).
* **Right:** Account Badge. `text-[10px]`, `uppercase`, `font-bold`, `bg-gray-100`, `text-gray-500`, `px-2`, `py-1`, `rounded`.


* **Row 2 (AI Summary):**
* **Container:** `mt-3`, `bg-slate-50`, `rounded-xl`, `p-3`, `border border-slate-100`.
* **Label:** Icon `Sparkles` (`w-3 h-3 text-blue-500`) + Text "SUMMARY" (`text-[9px] font-black text-blue-600 tracking-wider`).
* **Body:** `text-xs`, `text-slate-700`, `leading-relaxed`, `line-clamp-2` (max 2 lines).


* **Row 3 (Sender Context):**
* **Container:** `mt-3`, `flex`, `items-center`, `gap-2`.
* **Avatar:** `w-5 h-5`, `rounded-full`, `bg-gray-200`, `text-[9px]`, `font-bold`, `flex-center`.
* **Name:** `text-xs`, `font-medium`, `text-gray-400`.





### B. The "Detail" View (Z-Index: 50)

**Context:** Full-screen overlay triggered by tapping a card.

* **Transition:** Slide Up (`translate-y-100` -> `0`).
* **Background:** `bg-white`.

#### 1. The Detail Header

* **Layout:** Flex, Space-Between, `px-4`, `py-3`, `border-b border-gray-100`.
* **Left Action:** Button `ChevronDown` (Close).
* **Center Label:** Account Name (e.g., "WORK"). `text-xs`, `font-bold`, `text-gray-400`, `uppercase`.
* **Right Action:** Button `MoreHorizontal` (Context Menu placeholder).

#### 2. The Content Scroll Area

* **Padding:** `p-5`, `pb-32` (Bottom padding essential to clear the Floating Action Bar).
* **Subject:** `text-xl`, `font-bold`, `leading-snug`, `text-gray-900`, `mb-6`.
* **Draft Editor (The "Hero"):**
* **Visual Container:** `relative`, `group`.
* **Header:** "PROPOSED REPLY" (`text-[10px]`, `font-bold`, `text-green-600`, `bg-green-50`, `px-2`, `py-1`, `rounded-full`).
* **Decorations:** Vertical line (`w-0.5`, `bg-green-500`, `absolute`, `left-0`, `h-full`).
* **Textarea:**
* `w-full`, `bg-transparent`, `resize-none`, `outline-none`.
* `text-sm`, `leading-relaxed`, `text-gray-800`.
* `min-h-[150px]`.




* **Original Thread (Accordion):**
* **Trigger:** Button `flex justify-between items-center w-full`.
* **Label:** "ORIGINAL MESSAGE".
* **Icon:** `ChevronRight` (Rotates 90deg on open).
* **Content:** `whitespace-pre-wrap`, `font-serif` (Georgia/Times), `text-sm`, `text-gray-500`, `bg-gray-50`, `p-4`, `rounded-lg`.



#### 3. The Floating Action Bar (Sticky Bottom)

* **Position:** `fixed bottom-0 left-0 w-full`.
* **Background:** `bg-white` + `border-t border-gray-100`.
* **Padding:** `p-4`, `pb-safe`.
* **Shadow:** `shadow-[0_-4px_20px_rgba(0,0,0,0.05)]`.
* **Layout:** Grid, 2 columns (1fr 2fr).
* **Button 1 (Rewrite):**
* Style: `bg-gray-100`, `text-gray-900`.
* Icon: `RefreshCw`.
* Behavior: `active:scale-95`.


* **Button 2 (Approve):**
* Style: `bg-gray-900`, `text-white`.
* Icon: `Send` (or Check).
* Shadow: `shadow-lg shadow-gray-200`.
* Behavior: `active:scale-95`.



---

## 3. State Management & Logic (Alpine.js)

### Data Store (`triageApp`)

* `emails`: Array of objects.
* `selectedEmail`: Object | null.
* `loading`: Boolean.

### Behaviors

1. **Optimistic UI (Approval):**
* When "Approve" is tapped:
* 1. Immediately close the modal (`selectedEmail = null`).


* 2. Immediately remove the card from the `emails` array.


* 3. *Then* fire the API call (`POST /api/approve`).


* *Reasoning:* This makes the app feel "Instant" even if the API takes 500ms.


2. **Inbox Zero State:**
* If `emails.length === 0 && !loading`: Show specific SVG illustration centered vertically.


3. **Draft Editing:**
* The `<textarea>` in the Detail View must define `x-model="selectedEmail.draft"`.
* This creates 2-way binding so if the user types, the `selectedEmail` object updates in memory before sending.



---

## 4. Typography System (Tailwind)

* **Headings:** `font-sans`, `tracking-tight`, `font-bold`.
* **Body Text:** `font-sans`, `text-gray-600`.
* **Metadata/Labels:** `text-[10px]`, `uppercase`, `tracking-wider`, `font-bold`.
* **Email Body:** `font-serif` (Critical distinction to visually separate "My Draft" from "Their Email").

---

## 5. Iconography (Lucide)

Use the following strict mapping:

* **Refresh:** `refresh-cw`
* **AI/Summary:** `sparkles`
* **Close:** `chevron-down`
* **Expand:** `chevron-right`
* **Context:** `more-horizontal`
* **Send:** `send` (or `arrow-up-right`)
* **Inbox Zero:** `inbox` or `check-circle-2`
