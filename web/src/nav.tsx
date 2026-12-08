/**
 * The app bar across the top of every signed-in screen: the logo, the main sections and
 * your account. Everything is one click away from anywhere.
 */

import { PanelButtons } from '@studioapps/ui';
import { HUB, Link, usePath } from './router';
import { useSession } from './session';
import { useTheme } from './theme';

export const NAV = [
  { href: '/forms', label: 'Forms' },
  { href: '/settings', label: 'Settings' },
  // Behind StudioHub, people are managed there.
  ...(HUB ? [] : [{ href: '/users', label: 'Users' }]),
];

/** The logo. As a link it goes to Forms, the app's home. */
export function Brand({ link = false }: { link?: boolean }) {
  const mark = (
    <>
      ☑ <span class="brand__accent">Forms</span>
    </>
  );
  return link
    ? <Link href="/forms" class="brand brand--link">{mark}</Link>
    : <div class="brand">{mark}</div>;
}

export function AppBar() {
  const path = usePath();
  const { session, signOut } = useSession();
  const [theme, setTheme] = useTheme();
  const toggleTheme = () => setTheme(theme === 'dark' ? 'light' : 'dark');
  const current = (href: string) => path === href || path.startsWith(`${href}/`);

  return (
    <header class="app-bar">
      <Brand link />
      <nav aria-label="Main" class="app-bar__nav">
        {NAV.map((item) => (
          <Link key={item.href} href={item.href} class={`app-bar__link${current(item.href) ? ' is-active' : ''}`}
                aria-current={current(item.href) ? 'page' : undefined}>
            {item.label}
          </Link>
        ))}
      </nav>
      <div class="app-bar__user">
        <PanelButtons />
        {/* Behind StudioHub, its bar has who's signed in, their account and Sign out. */}
        {!HUB && (
          <Link href="/account" class={`app-bar__link${path === '/account' ? ' is-active' : ''}`}
                aria-current={path === '/account' ? 'page' : undefined}>
            {session.user.name || session.user.email}
          </Link>
        )}
        <button type="button" class="app-bar__link app-bar__button" onClick={toggleTheme}
                aria-label={theme === 'dark' ? 'Switch to light mode' : 'Switch to dark mode'}
                title={theme === 'dark' ? 'Light mode' : 'Dark mode'}>
          {theme === 'dark' ? '☀' : '☾'}
        </button>
        {!HUB && (
          <button type="button" class="app-bar__link app-bar__button" onClick={() => void signOut()}>
            Log out
          </button>
        )}
      </div>
    </header>
  );
}
