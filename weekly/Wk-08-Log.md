# Week 8 engineering log

The decision that took the most care this week was how to demonstrate recovery. The easiest ending for a live demo would have been three green ONLINE labels. Those labels answer only one question. They tell the operator that the gateway is hearing from the robots again. They say very little about what happened during the interruption.

I chose to check the session and the age of the data separately. Before the demonstration, the script reads each rover’s session ID and sample counter from the API. It starts with an ordinary STOP, then adds 300 milliseconds of delay in each direction and sends a second STOP with a lifetime of 100 milliseconds. The first command succeeds and the second expires. The recording shows both outcomes through the same operator panel.

I then cut the shared relay. The console stayed connected to the gateway, so I could see all three rovers go offline and the send button become unavailable. When the relay came back, the script waited for fresh positions. It also compared the session IDs, required the resumption counters to increase and checked that each sample counter advanced. In the recorded run the three rovers replayed 33, 29 and 32 samples respectively. I kept the counts in the release folder and left the session identifiers out.

Another option was to use the number of replayed samples as the pass condition. That would have made the check depend on reconnect timing and the exact instant the relay closed. A longer interruption could also overflow the buffer. Matching the sessions and checking progress gives a clearer result for this short outage. A separate loss test would be necessary to claim that every sample arrived.

The same distinction matters when describing scale. I kept the 250-connection write measurement alongside the much smaller concurrent patrol tests. A database that accepts telemetry quickly can still leave operators waiting for time-sensitive decisions. My handoff recommends repeating the command workload under controlled CPU load and measuring where each deadline is spent. That would help the next engineer choose between changing the scheduler, the database access pattern or the transport.
