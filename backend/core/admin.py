from django.contrib import admin
from .models import (ApiCase, ApiToken, Environment, GlobalVariable, MockRule,
                     NotifyConfig, OperationLog, PlatformConfig, Project,
                     ProjectMember, Run, RunResult, Schedule, Suite, UiCase,
                     UiStep, UserProfile)

for model in (Project, ApiCase, UiCase, UiStep, Environment, Run, RunResult,
              NotifyConfig, Suite, Schedule, GlobalVariable, MockRule,
              OperationLog, PlatformConfig, UserProfile, ProjectMember, ApiToken):
    admin.site.register(model)
