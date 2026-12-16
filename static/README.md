# Static frontend structure

The frontend is intentionally framework-free. Keep feature behavior in small ES
modules and keep styling split by responsibility.

## Entry points

- `index.html` defines the app shell and stable mount points.
- `style.css` imports all CSS modules in the required order.
- `js/main.js` initializes the feature modules after `DOMContentLoaded`.

## CSS

- `css/foundation/` contains tokens, reset/base rules, app layout, responsive
  rules and animations.
- `css/components/` contains styles for one UI area or component family.
- Add new CSS by creating a focused module and importing it from `style.css`.

## JavaScript

- `js/api.js` contains backend calls.
- `js/templates.js` contains render-only HTML helpers.
- `js/lib/` contains generic helpers with no product-specific behavior.
- `js/dashboard/` is the widget system (registry, scheduler, card shell, Großansicht);
  `js/widgets/` holds one file per dashboard card. New card = new widget file +
  one line in `registry.js` + `css/widgets/<id>.css`.
- Other feature modules: `commands.js` (input + history), `tiles.js` (Meine Kacheln +
  suggestions), `mailViewer.js`, `activity.js` (voice bubbles), `notes.js`, `logs.js`,
  `settings.js` and `tabs.js`.
- Modules talk through the `command-executed` DOM event instead of importing
  each other, e.g. the dashboard refreshes tasks/timers after a command.
