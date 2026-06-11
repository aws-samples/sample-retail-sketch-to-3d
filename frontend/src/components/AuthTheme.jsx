import { createTheme } from '@aws-amplify/ui-react';

export const theme = createTheme({
  name: 'editorial-studio-auth',
  tokens: {
    colors: {
      primary: {
        10:  { value: '#faf7f2' },
        20:  { value: '#f5f0e8' },
        40:  { value: '#d4c9b8' },
        60:  { value: '#b8986f' },
        80:  { value: '#1a1a1a' },
        90:  { value: '#111111' },
        100: { value: '#0a0a0a' },
      },
      secondary: {
        10:  { value: '#faf7f2' },
        20:  { value: '#ede4d6' },
        40:  { value: '#d4c0a0' },
        60:  { value: '#b8986f' },
        80:  { value: '#8b7355' },
        90:  { value: '#6b563f' },
        100: { value: '#4a3c2c' },
      },
      font: {
        primary:     { value: '#1a1a1a' },
        secondary:   { value: '#777169' },
        interactive: { value: '#b8986f' },
        hover:       { value: '#1a1a1a' },
        focus:       { value: '#1a1a1a' },
        active:      { value: '#1a1a1a' },
        inverse:     { value: '#faf8f5' },
      },
      background: {
        primary:   { value: 'transparent' },
        secondary: { value: 'transparent' },
      },
      border: {
        primary:   { value: '#E5E2DB' },
        secondary: { value: 'rgba(229, 226, 219, 0.6)' },
        tertiary:  { value: 'rgba(229, 226, 219, 0.3)' },
        focus:     { value: '#b8986f' },
      },
    },

    fonts: {
      default: {
        variable: { value: "'DM Sans', system-ui, sans-serif" },
        static:   { value: "'DM Sans', system-ui, sans-serif" },
      },
    },

    space: {
      xs:    { value: '0.5rem' },
      small: { value: '0.75rem' },
      medium:{ value: '1rem' },
      large: { value: '1.5rem' },
      xl:    { value: '2rem' },
      xxl:   { value: '3rem' },
    },

    radii: {
      xs:     { value: '0px' },
      small:  { value: '0px' },
      medium: { value: '0px' },
      large:  { value: '0px' },
      xl:     { value: '9999px' },
      xxl:    { value: '9999px' },
      xxxl:   { value: '9999px' },
    },

    shadows: {
      small:  { value: 'none' },
      medium: { value: 'none' },
      large:  { value: 'none' },
    },

    components: {
      authenticator: {
        router: {
          boxShadow: { value: 'none' },
          borderWidth: { value: '0px' },
          backgroundColor: { value: 'transparent' },
        },
        form: {
          padding: { value: '0' },
        },
      },

      button: {
        primary: {
          backgroundColor: { value: '#1a1a1a' },
          color: { value: '#faf8f5' },
          borderColor: { value: '#1a1a1a' },
          _hover: {
            backgroundColor: { value: '#2c2c2c' },
            color: { value: '#faf8f5' },
            borderColor: { value: '#2c2c2c' },
          },
          _active: {
            backgroundColor: { value: '#0a0a0a' },
            color: { value: '#faf8f5' },
            borderColor: { value: '#0a0a0a' },
          },
          _focus: {
            backgroundColor: { value: '#1a1a1a' },
            color: { value: '#faf8f5' },
            borderColor: { value: '#1a1a1a' },
            boxShadow: { value: '0 0 0 3px rgba(184, 152, 111, 0.12)' },
          },
        },
        link: {
          color: { value: '#8b7355' },
          _hover: {
            backgroundColor: { value: 'transparent' },
            color: { value: '#1a1a1a' },
          },
          _focus: {
            backgroundColor: { value: 'transparent' },
            color: { value: '#1a1a1a' },
          },
        },
        borderRadius: { value: '9999px' },
        fontWeight: { value: '500' },
      },

      fieldcontrol: {
        borderRadius: { value: '0px' },
        borderColor: { value: '#E5E2DB' },
        color: { value: '#1a1a1a' },
        fontSize: { value: '14px' },
        paddingBlockStart: { value: '0.875rem' },
        paddingBlockEnd: { value: '0.875rem' },
        _focus: {
          borderColor: { value: '#b8986f' },
          boxShadow: { value: '0 0 0 3px rgba(184, 152, 111, 0.08)' },
        },
      },

      tabs: {
        borderColor: { value: '#E5E2DB' },
        item: {
          color: { value: '#777169' },
          fontWeight: { value: '500' },
          fontSize: { value: '11px' },
          borderColor: { value: 'transparent' },
          _hover: {
            color: { value: '#1a1a1a' },
          },
          _focus: {
            color: { value: '#1a1a1a' },
          },
          _active: {
            color: { value: '#1a1a1a' },
            borderColor: { value: '#1a1a1a' },
            backgroundColor: { value: 'transparent' },
          },
        },
      },
    },
  },

  overrides: [
    {
      colorMode: 'light',
      tokens: {
        colors: {
          background: {
            primary: { value: 'transparent' },
            secondary: { value: 'transparent' },
          },
        },
      },
    },
  ],
});

// Amplify v6 auto-injects email/password/confirm_password when
// loginMechanisms=['email']; we re-declare them with explicit order so the
// custom phone field renders last instead of jumping to the top.
export const signUpFormFields = {
  signUp: {
    email:            { order: 1 },
    password:         { order: 2 },
    confirm_password: { order: 3 },
    phone_number: {
      order: 4,
      isRequired: false,
      label: 'Phone (optional)',
      placeholder: '6 12 34 56 78',
      dialCode: '+33',
      dialCodeList: ['+33', '+1', '+44', '+49', '+41', '+32', '+34', '+39', '+31', '+46'],
      descriptiveText: 'Notify me when 3D generation is done.',
    },
  },
};

export const components = {
  Header() {
    return (
      <div
        style={{
          paddingTop: 'clamp(3rem, 7vh, 6rem)',
          paddingBottom: 'clamp(2rem, 4vh, 3.5rem)',
          textAlign: 'center',
          animation: 'authFadeIn 0.8s cubic-bezier(0.16, 1, 0.3, 1) forwards',
        }}
      >
        <div
          style={{
            fontFamily:
              "'JetBrains Mono', Menlo, Monaco, Consolas, monospace",
            fontSize: '11px',
            letterSpacing: '0.1em',
            color: '#8b7355',
            marginBottom: '1.5rem',
            fontWeight: 500,
          }}
        >
          — WELCOME —
        </div>

        <h1
          style={{
            fontFamily: "'Cormorant Garamond', Georgia, serif",
            fontSize: 'clamp(2rem, 4.5vw + 0.5rem, 3.75rem)',
            fontWeight: 300,
            letterSpacing: '0.22em',
            textTransform: 'uppercase',
            color: '#1a1a1a',
            marginBottom: '1.25rem',
            lineHeight: 1.1,
          }}
        >
          Sketch-to-3D
        </h1>

        <div
          style={{
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            gap: '1.5rem',
            maxWidth: '16rem',
            margin: '0 auto 2rem',
          }}
        >
          <div
            style={{
              flex: 1,
              height: '1px',
              background: 'rgba(184, 152, 111, 0.35)',
            }}
          />
          <span
            style={{
              fontSize: '10px',
              letterSpacing: '0.3em',
              textTransform: 'uppercase',
              fontFamily: "'DM Sans', system-ui, sans-serif",
              whiteSpace: 'nowrap',
              color: '#8b7355',
              fontWeight: 500,
            }}
          >
            AI Design Studio
          </span>
          <div
            style={{
              flex: 1,
              height: '1px',
              background: 'rgba(184, 152, 111, 0.35)',
            }}
          />
        </div>

        <p
          style={{
            fontFamily:
              "'Cormorant Garamond', Georgia, serif",
            fontSize: 'clamp(14px, 1.3vw + 0.3rem, 17px)',
            color: '#777169',
            fontWeight: 400,
            fontStyle: 'italic',
            letterSpacing: '0.005em',
            maxWidth: '28rem',
            margin: '0 auto',
            lineHeight: 1.5,
          }}
        >
          From sketch to garment to 3D — a workbench for fashion
          designers.
        </p>
      </div>
    );
  },

  Footer() {
    return (
      <div
        style={{
          paddingTop: 'clamp(2rem, 4vh, 3rem)',
          paddingBottom: 'clamp(1.5rem, 3vh, 2.5rem)',
          textAlign: 'center',
          animation:
            'authFadeIn 0.8s cubic-bezier(0.16, 1, 0.3, 1) 0.3s both',
        }}
      >
        <div
          style={{
            width: '72px',
            height: '1px',
            background:
              'linear-gradient(90deg, transparent, rgba(184, 152, 111, 0.3), transparent)',
            margin: '0 auto 1.5rem',
          }}
        />

        <p
          style={{
            fontFamily:
              "'JetBrains Mono', Menlo, Monaco, Consolas, monospace",
            fontSize: '10px',
            color: '#A59F97',
            letterSpacing: '0.15em',
            textTransform: 'uppercase',
            fontWeight: 500,
            lineHeight: 1.6,
          }}
        >
          SKETCH · GARMENT · 3D
        </p>
        <p
          style={{
            marginTop: '0.5rem',
            fontSize: '9px',
            color: 'rgba(139, 115, 85, 0.5)',
            letterSpacing: '0.25em',
            textTransform: 'uppercase',
            fontFamily: "'DM Sans', system-ui, sans-serif",
            fontWeight: 500,
          }}
        >
          Built on AWS · Est. 2026
        </p>
      </div>
    );
  },
};
