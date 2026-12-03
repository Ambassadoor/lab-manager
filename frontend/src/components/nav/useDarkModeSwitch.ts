import { useColorScheme } from '@mui/material';

// The mode on screen ('light' or 'dark', never 'system') and a function to
// flip it. MUI saves the choice itself (localStorage 'mui-mode'), and until
// there is one it follows the OS. index.html reads the same key to paint the
// right background before the app loads.
export function useDarkModeSwitch() {
  const { mode, systemMode, setMode } = useColorScheme();
  const shown = mode === 'system' ? systemMode : mode;
  const toggle = () => setMode(shown === 'dark' ? 'light' : 'dark');
  return { mode: shown, toggle };
}
