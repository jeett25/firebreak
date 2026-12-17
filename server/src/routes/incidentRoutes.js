import { Router } from 'express';
import {
  commanderSchema,
  createIncidentSchema,
  listQuerySchema,
  noteSchema,
  postmortemSchema,
  transitionSchema,
  updateIncidentSchema,
} from '@sevline/shared';
import * as ctrl from '../controllers/incidentController.js';
import { requireAuth, requireRole } from '../middleware/auth.js';
import { validate } from '../middleware/validate.js';

const responder = requireRole('responder');

export const incidentRoutes = Router()
  .use(requireAuth)
  .get('/', validate(listQuerySchema, 'query'), ctrl.list)
  .post('/', validate(createIncidentSchema), ctrl.create)
  .get('/:id', ctrl.get)
  .patch('/:id', responder, validate(updateIncidentSchema), ctrl.update)
  .post('/:id/commander', responder, validate(commanderSchema), ctrl.takeCommand)
  .post('/:id/transitions', responder, validate(transitionSchema), ctrl.transition)
  .post('/:id/notes', validate(noteSchema), ctrl.addNote)
  .put('/:id/postmortem', responder, validate(postmortemSchema), ctrl.savePostmortem);

export const statsRoutes = Router().use(requireAuth).get('/', ctrl.stats);
