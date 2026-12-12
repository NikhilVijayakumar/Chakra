# Forecast

## Requirements
- Pace is tasks finished per day over the last 14 days; idle days since the first finished task in the window count.
- A project with a blocked task or one waiting on a person is `held`; its date assumes the hold clears today.
- A project with open tasks and no finished task in the window is `no_pace` and has no date.
- A release whose product and the project name contain each other gives the target; `late` means the forecast is after it.
- Only a person signed in to Dhi, or the CLI, may ask; companies the person cannot see are not included.
