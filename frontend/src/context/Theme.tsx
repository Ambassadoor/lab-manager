import { createTheme, ThemeProvider } from '@mui/material';
import { useEffect, type PropsWithChildren } from 'react';

//Theme to support light/dark mode
const theme = createTheme({
  colorSchemes: {
    light: {
      palette: {
        primary: {
          main: '#260859',
        },
        secondary: {
          main: '#ab8e44',
        },
      },
    },
    dark: {
      palette: {
        primary: {
          main: '#9d99c6',
          contrastText: '#ffffff',
        },
        secondary: {
          main: '#ab8e44',
        },
      },
    },
  },
  components: {
    MuiUseMediaQuery: { defaultProps: { noSsr: true } },
  },
});

export const Theme = ({ children }: PropsWithChildren) => {
  // index.html's pre-load colours have done their job once MUI's styles are
  // in; left on, they'd override the mode after the user toggles it.
  useEffect(() => {
    delete document.documentElement.dataset.bootMode;
  }, []);

  return <ThemeProvider theme={theme}>{children}</ThemeProvider>;
};
