import { DarkMode, LightMode } from '@mui/icons-material';
import { Switch } from '@mui/material';
import { type JSX } from 'react';
import { useDarkModeSwitch } from './useDarkModeSwitch';

/**
 * @requires A parent with a ThemeProvider with colorSchemes configured
 * @returns A MUI Switch component to handle toggling between dark & light modes
 */
export const DarkModeToggle = (): JSX.Element | null => {
  const { mode, toggle } = useDarkModeSwitch();

  if (!mode) return null;

  return (
    <Switch
      checked={mode === 'dark'}
      checkedIcon={<DarkMode />}
      icon={<LightMode />}
      onChange={toggle}
      edge="end"
    />
  );
};
