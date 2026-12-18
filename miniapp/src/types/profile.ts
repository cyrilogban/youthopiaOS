/**
 * UserProfile - our app's shape for the person's stored YouThopiaOS record.
 */
export interface UserProfile {
  /** The YouThopiaOS display name. Optional - may be unset (null in the DB). */
  displayName?: string;
}
