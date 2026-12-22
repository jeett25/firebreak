import { AlertTriangle, Check, RotateCw, X } from 'lucide-react';
import { useState } from 'react';
import { useDecideAction, useReloadAction } from '../../api/actions.js';
import { fieldErrors } from '../../api/client.js';
import {
  Button,
  Dialog,
  DialogBody,
  DialogClose,
  DialogContent,
  DialogFooter,
  Field,
  Textarea,
} from '../../ui/index.js';
import { ActionSummary } from './ActionSummary.jsx';
import { PlainText } from './ActionDetails.jsx';

const MIN_REASON = 3;

/**
 * A failure that belongs next to the buttons. A version conflict and a stale
 * transition are not the responder's mistake — someone else answered first — so both
 * carry the server's own sentence and a control that loads what actually happened.
 */
function DecisionError({ error, onReload }) {
  if (!error) return null;
  const recoverable =
    error.code === 'VERSION_CONFLICT' || error.code === 'INVALID_ACTION_TRANSITION';
  return (
    <div
      role="alert"
      className="flex flex-wrap items-center gap-x-3 gap-y-2 rounded-[var(--radius-control)] border border-sev3/50 bg-sev3/5 px-3 py-2 text-sm"
    >
      <AlertTriangle className="size-4 shrink-0 text-sev3" strokeWidth={1.5} aria-hidden />
      <span className="min-w-0 text-ink">{error.message}</span>
      {error.code && error.code !== 'UNKNOWN' && (
        <span className="mono text-2xs text-subtle">{error.code}</span>
      )}
      {recoverable && (
        <Button variant="secondary" size="xs" className="ml-auto" onClick={onReload}>
          <RotateCw className="size-3.5" strokeWidth={1.5} aria-hidden />
          Reload this action
        </Button>
      )}
    </div>
  );
}

export function DecisionBar({ action, incidentId }) {
  const decide = useDecideAction(action.id, incidentId);
  const reload = useReloadAction(action.id, incidentId);
  const [rejecting, setRejecting] = useState(false);
  const [reason, setReason] = useState('');
  const [reasonTouched, setReasonTouched] = useState(false);
  const [confirmOpen, setConfirmOpen] = useState(false);

  const serverFieldError = fieldErrors(decide.error?.details).reason;
  // The server enforces the minimum too; checking it here means the responder is told
  // before they send a rejection, not after the round trip.
  const tooShort = reason.trim().length < MIN_REASON;
  const reasonError =
    (reasonTouched && tooShort && 'Say why you are rejecting this action') ||
    serverFieldError ||
    undefined;

  function submit(decision, reasonText = '') {
    if (decide.isPending) return; // Approvals are not optimistic: one in flight at a time.
    decide.mutate(
      { decision, reason: reasonText, version: action.version },
      {
        onSuccess: () => {
          setConfirmOpen(false);
          setRejecting(false);
        },
      },
    );
  }

  function submitRejection(event) {
    event.preventDefault();
    setReasonTouched(true);
    if (tooShort) return;
    submit('reject', reason.trim());
  }

  const approveLabel = `Approve ${action.actionType}`;
  const needsConfirmation = action.tier === 2;

  return (
    <div className="grid gap-3 border-t border-line px-4 py-3">
      <DecisionError error={decide.error} onReload={reload} />

      {rejecting ? (
        <form onSubmit={submitRejection} className="grid gap-2.5">
          <Field
            label="Why are you rejecting this?"
            hint="The agent reads this, and it stays on the incident's record."
            error={reasonError}
            required
          >
            {(props) => (
              <Textarea
                {...props}
                autoFocus
                rows={3}
                maxLength={2000}
                placeholder="The flag is not the cause: the error rate moved before it was changed."
                value={reason}
                onChange={(e) => setReason(e.target.value)}
                onBlur={() => setReasonTouched(true)}
              />
            )}
          </Field>
          <div className="flex items-center gap-2">
            <Button
              type="submit"
              variant="danger"
              loading={decide.isPending}
              aria-label={`Reject ${action.actionType}`}
            >
              <X className="size-4" strokeWidth={1.5} aria-hidden />
              Confirm rejection
            </Button>
            <Button
              type="button"
              variant="ghost"
              disabled={decide.isPending}
              onClick={() => {
                setRejecting(false);
                setReasonTouched(false);
                decide.reset();
              }}
            >
              Cancel
            </Button>
          </div>
        </form>
      ) : (
        <div className="flex flex-wrap items-center gap-2">
          <Button
            variant="primary"
            size="md"
            aria-label={approveLabel}
            loading={decide.isPending && !confirmOpen}
            onClick={() => (needsConfirmation ? setConfirmOpen(true) : submit('approve'))}
          >
            <Check className="size-4" strokeWidth={1.5} aria-hidden />
            Approve
          </Button>
          <Button
            variant="secondary"
            size="md"
            aria-label={`Reject ${action.actionType}`}
            disabled={decide.isPending}
            onClick={() => setRejecting(true)}
          >
            Reject
          </Button>
          <span className="ml-auto text-xs text-subtle">
            Approving hands this to the remediation service, which runs it against production.
          </span>
        </div>
      )}

      {/* The confirmation names the action and its params, so nobody can answer a
          generic "are you sure" without reading what they are about to run. */}
      <Dialog open={confirmOpen} onOpenChange={(open) => !decide.isPending && setConfirmOpen(open)}>
        <DialogContent
          title="Approve this action?"
          description="It is a tier 2 action: it changes production as soon as remediation picks it up."
          width="lg"
        >
          <DialogBody className="grid gap-3.5">
            <ActionSummary action={action} size="lg" />
            <div>
              <h4 className="meta mb-1">Blast radius</h4>
              <PlainText>{action.blastRadius}</PlainText>
            </div>
            <div>
              <h4 className="meta mb-1">Undo plan</h4>
              <PlainText>{action.undoPlan}</PlainText>
            </div>
          </DialogBody>
          <DialogFooter>
            <DialogClose asChild>
              <Button variant="ghost" disabled={decide.isPending}>
                Cancel
              </Button>
            </DialogClose>
            <Button
              variant="primary"
              size="md"
              aria-label={approveLabel}
              loading={decide.isPending}
              onClick={() => submit('approve')}
            >
              <Check className="size-4" strokeWidth={1.5} aria-hidden />
              {approveLabel}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}
