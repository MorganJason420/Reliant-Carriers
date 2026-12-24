import { useEffect, useState } from 'react';
import '../components.css';
import { cancelInvite, getTeam, inviteToTeam, setAccess } from '../api';
import { roleNames } from '../homePath';
import { formatDate } from '../tripText';

// After the # so it is never sent to a web server, where it could end up in a log
const inviteLink = (token) => `${window.location.origin}/signup#invite=${token}`;

function NewInvite({ invite }) {
    const [copied, setCopied] = useState(false);
    const link = inviteLink(invite.token);

    const copy = async () => {
        try {
            await navigator.clipboard.writeText(link);
            setCopied(true);
        } catch {
            setCopied(false); // some browsers refuse, but the link can still be selected
        }
    };

    return (
        <div className="new-invite">
            <label htmlFor="invite-link">Send this link to {invite.name}. It works once, for 7 days, and is only shown now.</label>
            <input id="invite-link" type="text" readOnly value={link} onFocus={(e) => e.target.select()} />
            <button type="button" className="profile-save" onClick={copy}>{copied ? 'Copied' : 'Copy link'}</button>
        </div>
    );
}

function TeamPage({ onLogout }) {
    const [team, setTeam] = useState(null);
    const [message, setMessage] = useState('Loading your team...');
    const [form, setForm] = useState({ name: '', role: 'driver' });
    const [newInvite, setNewInvite] = useState(null);
    const [isBusy, setIsBusy] = useState(false);

    useEffect(() => {
        getTeam()
            .then((response) => {
                setTeam(response.data);
                setMessage('');
            })
            .catch((error) => {
                if (error.response?.status === 401) onLogout();
                else setMessage('We could not load your team. Please refresh the page to try again.');
            });
    }, [onLogout]);

    // Runs one change, then gets the team again so the page always matches Django
    const change = async (action, done) => {
        setIsBusy(true);
        setMessage('');
        try {
            const response = await action();
            setTeam((await getTeam()).data);
            setMessage(done);
            return response.data;
        } catch (error) {
            if (error.response?.status === 401) onLogout();
            else setMessage(error.response?.data?.detail || 'That did not work. Please try again.');
            return null;
        } finally {
            setIsBusy(false);
        }
    };

    const handleInvite = async (e) => {
        e.preventDefault();
        setNewInvite(null);
        const invite = await change(() => inviteToTeam(form), 'The invite is ready.');
        if (invite) {
            setNewInvite(invite);
            setForm({ ...form, name: '' });
        }
    };

    const handleCancel = async (invite) => {
        await change(() => cancelInvite(invite.id), `The invite for ${invite.name} was cancelled.`);
        if (newInvite?.id === invite.id) setNewInvite(null);
    };

    const handleAccess = (member) => {
        const remove = member.is_active;
        if (remove && !window.confirm(`Remove access for ${member.name}? They will be logged out. Their trips and logs stay.`)) return;
        change(() => setAccess(member.id, !remove), `${member.name} ${remove ? 'no longer has' : 'has'} access.`);
    };

    return (
        <div className="trips-page">
            <h1 className="info-title">TEAM</h1>
            {team && <p>{team.company}</p>}
            <p role="status">{message}</p>

            {team && (
                <>
                    <section className="trip-section">
                        <h2>INVITE SOMEONE</h2>
                        <p>Drivers see their own trips. Dispatchers work in the office. Owners can also manage this page.</p>
                        <form className="profile-form fuel-form" onSubmit={handleInvite}>
                            <div>
                                <label htmlFor="invite-name">Their name</label>
                                <input
                                    id="invite-name" type="text" required maxLength={100} value={form.name}
                                    onChange={(e) => setForm({ ...form, name: e.target.value })}
                                />
                            </div>
                            <div>
                                <label htmlFor="invite-role">Role</label>
                                <select id="invite-role" value={form.role} onChange={(e) => setForm({ ...form, role: e.target.value })}>
                                    <option value="driver">Driver</option>
                                    <option value="dispatcher">Dispatcher</option>
                                    <option value="owner">Owner</option>
                                </select>
                            </div>
                            <button className="profile-save" type="submit" disabled={isBusy}>Create invite link</button>
                        </form>
                        {newInvite && <NewInvite key={newInvite.id} invite={newInvite} />}
                    </section>

                    {team.invites.length > 0 && (
                        <section className="trip-section">
                            <h2>WAITING TO JOIN</h2>
                            <ul className="team-list">
                                {team.invites.map((invite) => (
                                    <li key={invite.id}>
                                        <div>
                                            <strong>{invite.name}</strong>
                                            <span>{roleNames[invite.role]}, until {formatDate(invite.expires_at)}</span>
                                        </div>
                                        <button type="button" disabled={isBusy} aria-label={`Cancel invite for ${invite.name}`} onClick={() => handleCancel(invite)}>Cancel</button>
                                    </li>
                                ))}
                            </ul>
                        </section>
                    )}

                    <section className="trip-section">
                        <h2>PEOPLE</h2>
                        <ul className="team-list">
                            {team.members.map((member) => (
                                <li key={member.id}>
                                    <div>
                                        <strong>{member.name}{member.is_me && ' (you)'}</strong>
                                        <span>{roleNames[member.role]} | {member.username}{member.email && ` | ${member.email}`}</span>
                                        {!member.is_active && <span>Access removed</span>}
                                    </div>
                                    {member.can_change && (
                                        <button
                                            type="button" disabled={isBusy} onClick={() => handleAccess(member)}
                                            aria-label={`${member.is_active ? 'Remove' : 'Restore'} access for ${member.name}`}
                                        >
                                            {member.is_active ? 'Remove access' : 'Restore access'}
                                        </button>
                                    )}
                                </li>
                            ))}
                        </ul>
                    </section>
                </>
            )}
        </div>
    );
}

export default TeamPage;
