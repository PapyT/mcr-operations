# MCR interface system

## Identity
A geometric MCR lettermark in a compact navy field. An amber oil-drop detail provides a restrained link to the lubricant business. The same SVG identity appears in the staff login, sidebar and browser favicon. No cartoon product illustrations or spare-parts concepts are used.

## Foundations
Typography: local Inter when available, then Segoe UI, Arial and system sans-serif. No remote font dependency. Main headings use a restrained 26–32px scale; body copy 13–14px, data 12px, secondary labels 10–12px. Monetary values use tabular figures and Nigerian naira formatting.

Light tokens: page #f3f5f7; panel #ffffff; text #192737; muted #566779; border #dce3e9; navigation #101f30; amber #dca04b. Dark tokens: page #0d1621; panel #152230; text #e4eaf1; muted #a6b5c5; border #304151. Amber buttons use dark text. Status badges use text, color and a dot rather than color alone.

Spacing: 8/12/16/20/24/32px rhythm, 7px control corners and 12px panels. Forms use associated labels, consistent 44px inputs and aligned footers. Icons use an inline 24px SVG stroke system. Cards prioritize the value, definition and record scope without invented trends.

## Components
Reusable shell, page headers, action buttons, KPI cards, panels, scrollable data tables, semantic status tags, notices, toasts, product tiles, cart controls, fields/selects, modal dialogs and empty states. Shared tokens and component styles are in static/styles.css; renderer helpers are in static/app.js.

## Behavior
System-driven light/dark theme through prefers-color-scheme. Hover/press feedback, short panel/dialog motion and reduced-motion overrides. Dialogs trap keyboard focus, close with Escape, restore focus and make the underlying workspace inert. Mobile navigation follows the same focus and Escape conventions. Errors use accessible alerts; saved records use status announcements. Tables have headings and keyboard-scrollable wrappers. A skip link targets the main workspace.

## Responsive layout
Desktop: persistent sidebar, four KPI columns and split operational panels. Tablet: two KPI columns and stacked secondary panels. At 860px navigation becomes a drawer and POS stacks. Narrow mobile: two KPI columns, two product columns, single-column forms and compact dialog padding. Tables scroll inside their own region instead of widening the page.
