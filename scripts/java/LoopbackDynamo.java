// Starts DynamoDB Local like "java -jar DynamoDBLocal.jar", but listening on 127.0.0.1 only.
// The stock jar has no host option and listens on every address, which would put the database on the Wi-Fi.
// scripts/local.py runs this file directly: java -cp "DynamoDBLocal.jar:DynamoDBLocal_lib/*" LoopbackDynamo.java -inMemory -port 8000
import java.lang.reflect.Field;
import org.eclipse.jetty.server.Connector;
import org.eclipse.jetty.server.Server;
import org.eclipse.jetty.server.ServerConnector;
import software.amazon.dynamodb.services.local.main.ServerRunner;
import software.amazon.dynamodb.services.local.server.DynamoDBProxyServer;

public class LoopbackDynamo {
    public static void main(String[] args) throws Exception {
        DynamoDBProxyServer dynamo = ServerRunner.createServerFromCommandLineArgs(args);
        Field field = DynamoDBProxyServer.class.getDeclaredField("server");
        field.setAccessible(true);
        Server jetty = (Server) field.get(dynamo);
        for (Connector connector : jetty.getConnectors()) {
            ((ServerConnector) connector).setHost("127.0.0.1");
        }
        dynamo.safeStart();
        dynamo.join();
    }
}
