import { useState } from 'react';

// A password box with an eye button to see what was typed. Takes the same props as an <input>.
function PasswordInput(props) {
    const [isShown, setIsShown] = useState(false);

    return (
        <span className="password-box">
            <input {...props} type={isShown ? 'text' : 'password'} autoCapitalize="none" spellCheck="false" />
            <button
                type="button" // so pressing it doesn't send the form
                onClick={() => setIsShown(!isShown)}
                aria-label={isShown ? 'Hide password' : 'Show password'}
            >
                <svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden="true">
                    <path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12z" />
                    <circle cx="12" cy="12" r="3" />
                    {isShown && <path d="M4 4l16 16" />}
                </svg>
            </button>
        </span>
    );
}

export default PasswordInput;
