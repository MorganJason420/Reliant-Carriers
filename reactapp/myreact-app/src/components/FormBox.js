import PasswordInput from './PasswordInput';

// One labelled box in a form, with Django's reason underneath when it refuses the value.
// type is an input type, 'textarea' for long text, or 'select' with options as [[value, label], ...].
function FormBox({ id, label, type = 'text', options, error, onChange, optionalLabel, isWide, ...rest }) {
    const shared = {
        id,
        'aria-invalid': Boolean(error),
        'aria-describedby': error ? `${id}-error` : undefined,
        onChange: (e) => onChange(e.target.value),
        ...rest,
    };
    return (
        <div className={isWide ? 'wide-box' : undefined}>
            <label htmlFor={id}>{label}</label>
            {type === 'select' ? (
                <select {...shared}>
                    <option value="" disabled={rest.required}>{rest.required ? 'Choose one' : optionalLabel || 'Not set'}</option>
                    {options.map(([value, text]) => <option key={value} value={value}>{text}</option>)}
                </select>
            ) : type === 'textarea' ? <textarea rows="6" {...shared} />
                : type === 'password' ? <PasswordInput {...shared} /> : <input type={type} {...shared} />}
            {error && <p id={`${id}-error`} className="field-error">{[].concat(error).join(' ')}</p>}
        </div>
    );
}

export default FormBox;
