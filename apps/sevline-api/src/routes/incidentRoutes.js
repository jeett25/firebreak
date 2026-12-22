import { Router } from 'express';
import {
  acceptDraftSchema,
  actionDecisionSchema,
  actionResultSchema,
  commanderSchema,
  createActionSchema,
  createIncidentSchema,
  findingSchema,
  listQuerySchema,
  noteSchema,
  postmortemDraftSchema,
  postmortemSchema,
  transitionSchema,
  updateIncidentSchema,
} from '@sevline/shared';
import * as ctrl from '../controllers/incidentController.js';
import { streamIncident } from '../controllers/streamController.js';
import { requireAuth, requireCapability } from '../middleware/auth.js';
import { validate } from '../middleware/validate.js';

// Routes name the capability they need; who holds it is decided by the table in
// @sevline/shared, so there is one place to read the permission rules.
const needs = requireCapability;

export const incidentRoutes = Router()
  .use(requireAuth)
  .get('/', validate(listQuerySchema, 'query'), ctrl.list)
  .post('/', needs('incident:create'), validate(createIncidentSchema), ctrl.create)
  .get('/:id', ctrl.get)
  .get('/:id/events', streamIncident)
  .patch('/:id', needs('incident:edit'), validate(updateIncidentSchema), ctrl.update)
  .post('/:id/commander', needs('incident:command'), validate(commanderSchema), ctrl.takeCommand)
  .post(
    '/:id/transitions',
    needs('incident:transition'),
    validate(transitionSchema),
    ctrl.transition,
  )
  .post('/:id/notes', needs('note:add'), validate(noteSchema), ctrl.addNote)
  .put(
    '/:id/postmortem',
    needs('postmortem:write'),
    validate(postmortemSchema),
    ctrl.savePostmortem,
  )
  .put(
    '/:id/postmortem-draft',
    needs('postmortem-draft:write'),
    validate(postmortemDraftSchema),
    ctrl.savePostmortemDraft,
  )
  .post(
    '/:id/postmortem-draft/accept',
    needs('postmortem-draft:accept'),
    validate(acceptDraftSchema),
    ctrl.acceptPostmortemDraft,
  )
  .post('/:id/findings', needs('finding:add'), validate(findingSchema), ctrl.addFinding)
  .get('/:id/actions', needs('action:read'), ctrl.listActions)
  .post('/:id/actions', needs('action:create'), validate(createActionSchema), ctrl.createAction);

export const actionRoutes = Router()
  .use(requireAuth)
  .get('/:id', needs('action:read'), ctrl.getAction)
  .post('/:id/decision', needs('action:decide'), validate(actionDecisionSchema), ctrl.decideAction)
  .post(
    '/:id/result',
    needs('action:result'),
    validate(actionResultSchema),
    ctrl.reportActionResult,
  );

export const statsRoutes = Router().use(requireAuth).get('/', ctrl.stats);
