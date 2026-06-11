import { useEffect, useState } from 'react';
import { createPortal } from 'react-dom';
import { motion, AnimatePresence } from 'framer-motion';
import { Check } from 'lucide-react';

/**
 * Live password strength hints, portal-mounted right under Amplify's
 * password input. Rules mirror the Cognito user pool policy
 * (12+ chars, 1 upper, 1 lower, 1 number, 1 symbol).
 */

const RULES = [
  { id: 'length', label: 'At least 12 characters', test: (v) => v.length >= 12 },
  { id: 'upper',  label: 'An uppercase letter',    test: (v) => /[A-Z]/.test(v) },
  { id: 'lower',  label: 'A lowercase letter',     test: (v) => /[a-z]/.test(v) },
  { id: 'number', label: 'A number',               test: (v) => /\d/.test(v) },
  { id: 'symbol', label: 'A symbol (e.g. !@#$%)',  test: (v) => /[\^$*.\[\]{}()?\-"!@#%&/,><':;|_~`+=]/.test(v) },
];

export default function PasswordRequirements() {
  const [value, setValue] = useState('');
  const [isFocused, setIsFocused] = useState(false);
  const [hasInteracted, setHasInteracted] = useState(false);
  const [mountTarget, setMountTarget] = useState(null);

  // Track Amplify's password input across re-renders and expose a portal
  // mount target right below it.
  useEffect(() => {
    let currentInput = null;
    let mountEl = null;

    const attach = () => {
      // Only coach on the signup tab; sign-in / forgot-password have no
      // signup wrapper and we skip attaching.
      const signupForm = document.querySelector(
        '[data-amplify-authenticator-signup]'
      );

      // Coach the first password input only (there is also a confirm field).
      const input = signupForm
        ? signupForm.querySelector('input[type="password"]')
        : null;

      if (!input) {
        if (currentInput?._pwReqCleanup) {
          currentInput._pwReqCleanup();
          currentInput = null;
        }
        if (mountEl && mountEl.parentNode) {
          mountEl.parentNode.removeChild(mountEl);
          mountEl = null;
        }
        setMountTarget(null);
        setValue('');
        setHasInteracted(false);
        setIsFocused(false);
        return;
      }

      if (input === currentInput) return;

      if (currentInput?._pwReqCleanup) currentInput._pwReqCleanup();
      if (mountEl && mountEl.parentNode) mountEl.parentNode.removeChild(mountEl);

      currentInput = input;

      const fieldWrapper =
        input.closest('.amplify-field') ||
        input.closest('[class*="Field"]') ||
        input.parentElement;

      mountEl = document.createElement('div');
      mountEl.setAttribute('data-pw-requirements-mount', '');
      fieldWrapper.parentNode.insertBefore(mountEl, fieldWrapper.nextSibling);
      setMountTarget(mountEl);

      const onInput = (e) => {
        setValue(e.target.value);
        setHasInteracted(true);
      };
      const onFocus = () => setIsFocused(true);
      const onBlur = () => setIsFocused(false);

      input.addEventListener('input', onInput);
      input.addEventListener('focus', onFocus);
      input.addEventListener('blur', onBlur);

      input._pwReqCleanup = () => {
        input.removeEventListener('input', onInput);
        input.removeEventListener('focus', onFocus);
        input.removeEventListener('blur', onBlur);
      };

      setValue(input.value || '');
      setHasInteracted(false);
      setIsFocused(document.activeElement === input);
    };

    // Observe the entire body — Amplify re-mounts the form when switching
    // between Sign In / Create Account tabs.
    const observer = new MutationObserver(() => attach());
    observer.observe(document.body, { childList: true, subtree: true });

    requestAnimationFrame(attach);

    return () => {
      observer.disconnect();
      if (currentInput?._pwReqCleanup) currentInput._pwReqCleanup();
      if (mountEl && mountEl.parentNode) mountEl.parentNode.removeChild(mountEl);
    };
  }, []);

  const shouldShow = hasInteracted && (isFocused || value.length > 0);
  const allValid = RULES.every((r) => r.test(value));

  if (!mountTarget) return null;

  return createPortal(
    <AnimatePresence>
      {shouldShow && !allValid && (
        <motion.div
          initial={{ opacity: 0, height: 0, marginTop: 0 }}
          animate={{ opacity: 1, height: 'auto', marginTop: 8 }}
          exit={{ opacity: 0, height: 0, marginTop: 0 }}
          transition={{ duration: 0.3, ease: [0.16, 1, 0.3, 1] }}
          className="overflow-hidden"
        >
          <ul className="space-y-1.5 py-2 px-1">
            {RULES.map((rule) => {
              const met = rule.test(value);
              return (
                <li
                  key={rule.id}
                  className="flex items-center gap-2.5"
                  style={{
                    fontFamily: "'DM Sans', system-ui, sans-serif",
                    fontSize: '11px',
                    letterSpacing: '0.01em',
                  }}
                >
                  <motion.span
                    animate={{
                      scale: met ? 1 : 0.7,
                      opacity: met ? 1 : 0.3,
                    }}
                    transition={{ duration: 0.3, ease: [0.16, 1, 0.3, 1] }}
                    className={`flex items-center justify-center flex-shrink-0 w-3.5 h-3.5 rounded-full ${
                      met ? 'bg-luxury-ink text-luxury-cream' : 'border border-editorial-chalk'
                    }`}
                  >
                    {met && <Check className="w-2 h-2" strokeWidth={3} />}
                  </motion.span>
                  <motion.span
                    animate={{
                      color: met ? '#1a1a1a' : '#A59F97',
                    }}
                    transition={{ duration: 0.3, ease: [0.16, 1, 0.3, 1] }}
                  >
                    {rule.label}
                  </motion.span>
                </li>
              );
            })}
          </ul>
        </motion.div>
      )}
    </AnimatePresence>,
    mountTarget
  );
}
