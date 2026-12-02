# Week 04 engineering log

This week I connected the command API to a persisted delivery lifecycle and made command admission a robot-side decision. PostgreSQL stores commands, control leases and audit entries. The simulator keeps a local SQLite command journal so a retry can return the previous outcome after a connection or process restart. Command IDs and expiry times stay fixed across delivery attempts.

The hardest boundary was between durable bookkeeping and an action that changes the robot. Reserving an identity before movement prevents a retry from starting the same command twice. However, the reservation itself takes time. A command can be valid before a disk write and expired afterward. I added a second deadline check after the reservation and a regression test that deliberately delays persistence. The robot records its execution start immediately around the action, which lets the network experiments compare that timestamp with the immutable expiry.

The gateway and robot can also learn about an outcome at different times. A gateway deadline may elapse while a valid robot result is still travelling through the network. I retained late robot outcomes in an explicit robot_status field and append-only audit entries. On reconnect, the robot reports recent outcomes and its executing command identity. The gateway can resolve pending delivery and avoid presenting abandoned motion as ongoing execution.

Exclusive control required coordination at the database boundary. Inserting the robot resource row before locking it covers the initial acquisition race. The concurrent PostgreSQL test repeatedly sends two operators through independent store instances and checks that exactly one acquires the lease. Operator presence identities prevent an old connection's cleanup from releasing a renewed connection's control.

For the Fari scenario, I added event messages and a platform field, then tested a configuration that emits mode changes without continuous position telemetry. The reconnect snapshot omits pose for that configuration. I also built a Java 17 reference client and verified its handshake, heartbeat, telemetry and STOP acknowledgements against the same gateway.

The next persistence phase can build on the command and audit records while adding mission and historical telemetry models. The midpoint live demo and supervisor review remain pending. This week's submission includes the executable safety checks, measured results and command semantics.
