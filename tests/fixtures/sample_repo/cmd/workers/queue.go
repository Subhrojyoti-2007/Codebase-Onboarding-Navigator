package workers

func EnqueueSyncJob(repoID string) string {
	return "queued:" + repoID
}
