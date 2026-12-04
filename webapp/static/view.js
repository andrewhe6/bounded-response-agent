// How this viewer likes the page (DASH-4): which panels are folded, and the theme. Both are kept in this browser's
// own storage, never sent to the server; a browser that keeps nothing gets the defaults (folded, and the computer's
// own theme).

const THEMES = ['auto', 'light', 'dark'];

function stored(key) {
  try {
    return window.localStorage.getItem(key);
  } catch {
    return null;
  }
}

function keep(key, value) {
  try {
    window.localStorage.setItem(key, value);
  } catch {
    // nothing kept: the default next time
  }
}

// Pure: the theme after this one, and its button's words.
export function nextTheme(current) {
  return THEMES[(THEMES.indexOf(current) + 1) % THEMES.length] || 'auto';
}

export function themeLabel(theme) {
  return theme === 'auto' ? 'Theme: auto' : `Theme: ${theme}`;
}

function applyTheme(theme) {
  const root = document.documentElement;
  if (theme === 'auto') delete root.dataset.theme;
  else root.dataset.theme = theme;
  const button = document.getElementById('theme-toggle');
  if (button) {
    button.textContent = themeLabel(theme);
    button.setAttribute('aria-label', theme === 'auto' ? 'Theme: auto, follows this computer' : `Theme: ${theme}`);
  }
}

export function setupTheme() {
  let theme = THEMES.includes(stored('bra.theme')) ? stored('bra.theme') : 'auto';
  applyTheme(theme);
  const button = document.getElementById('theme-toggle');
  if (button) {
    button.addEventListener('click', () => {
      theme = nextTheme(theme);
      keep('bra.theme', theme);
      applyTheme(theme);
    });
  }
}

// A fold starts as the page sets it (open or folded) until this viewer opens or closes it; then that is remembered.
// A link into one opens it.
export function setupFolds(linked = '') {
  for (const fold of document.querySelectorAll('details[data-fold]')) {
    const key = `bra.fold.${fold.dataset.fold}`;
    const kept = stored(key);
    fold.open = (kept ? kept === 'open' : fold.hasAttribute('open'))
      || Boolean(linked && fold.querySelector(`#${CSS.escape(linked)}`));
    fold.addEventListener('toggle', () => keep(key, fold.open ? 'open' : 'closed'));
  }
}

// DASH-12: the sidebar folds to a slim rail (its button, the health dot and what waits) and opens again; the choice is
// remembered for this viewer.
export function setupSidebar() {
  const button = document.getElementById('side-toggle');
  if (!button) return;
  const apply = (folded) => {
    document.body.classList.toggle('side-collapsed', folded);
    button.setAttribute('aria-expanded', folded ? 'false' : 'true');
    const words = folded ? 'Open the sidebar' : 'Collapse the sidebar';
    button.setAttribute('aria-label', words);
    button.title = words;
    button.firstElementChild.textContent = folded ? '\u00bb' : '\u00ab';
  };
  apply(stored('bra.sidebar') === 'folded');
  button.addEventListener('click', () => {
    const folded = !document.body.classList.contains('side-collapsed');
    keep('bra.sidebar', folded ? 'folded' : 'open');
    apply(folded);
  });
}
